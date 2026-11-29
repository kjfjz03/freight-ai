import argparse
import json
import sys
import time
from pathlib import Path

from ai.ocr.pdf_ocr_service import extract_pdf_pages
from backend.app.evaluation.metrics import evaluate_prediction_records
from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema
from backend.app.services.document_service import MAX_FILE_SIZE
from backend.app.services.extraction_service import (
    MODEL_NAME,
    extract_cmr_fields,
    extract_invoice_fields,
)
from backend.app.services.shipment_validation_service import compare_cmr_and_invoice


_DISCREPANCY_FIELDS = {"shipper", "receiver", "gross_weight_kg"}


def _read_dataset(dataset_path: Path) -> list[dict]:
    records = []
    seen_ids = set()

    with dataset_path.open(encoding="utf-8") as dataset_file:
        for line_number, line in enumerate(dataset_file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{dataset_path.name}:{line_number}: invalid JSON"
                ) from exc
            if not isinstance(record, dict):
                raise ValueError(
                    f"{dataset_path.name}:{line_number}: each row must be an object"
                )

            record_id = record.get("record_id")
            if not isinstance(record_id, str) or not record_id.strip():
                raise ValueError(
                    f"{dataset_path.name}:{line_number}: "
                    "record_id must be a non-empty string"
                )
            if record_id in seen_ids:
                raise ValueError(f"Duplicate record_id: {record_id}")
            seen_ids.add(record_id)

            expected = record.get("expected")
            if not isinstance(expected, dict):
                raise ValueError(f"{record_id}: expected must be an object")

            for kind, schema in (("cmr", CMRSchema), ("invoice", InvoiceSchema)):
                fields = expected.get(kind)
                if not isinstance(fields, dict):
                    raise ValueError(f"{record_id}: expected.{kind} must be an object")
                unknown_fields = set(fields) - set(schema.model_fields)
                if unknown_fields:
                    raise ValueError(
                        f"{record_id}: unknown {kind} labels: "
                        f"{', '.join(sorted(unknown_fields))}"
                    )
                schema.model_validate(fields)

            discrepancies = expected.get("discrepancies")
            if (
                not isinstance(discrepancies, list)
                or any(
                    not isinstance(field, str)
                    or field not in _DISCREPANCY_FIELDS
                    for field in discrepancies
                )
            ):
                raise ValueError(
                    f"{record_id}: expected.discrepancies must contain only "
                    "shipper, receiver, or gross_weight_kg"
                )

            for field in ("cmr_pdf", "invoice_pdf"):
                if not isinstance(record.get(field), str) or not record[field]:
                    raise ValueError(f"{record_id}: {field} must be a file path")

            records.append(record)

    if not records:
        raise ValueError("The evaluation dataset contains no records.")
    return records


def _load_pdf(dataset_path: Path, relative_path: str) -> tuple[bytes, Path]:
    pdf_path = (dataset_path.parent / relative_path).resolve()
    if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
        raise ValueError(f"Evaluation PDF does not exist: {relative_path}")

    file_bytes = pdf_path.read_bytes()
    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError(f"Evaluation PDF exceeds the 10 MB limit: {relative_path}")
    if not file_bytes.startswith(b"%PDF-"):
        raise ValueError(f"Evaluation file is not a PDF: {relative_path}")

    return file_bytes, pdf_path


def _combine_pages(pages: list[dict]) -> str:
    return "\n\n".join(
        f"--- PAGE {page['page']} ---\n{page['text']}"
        for page in pages
    )


def _document_metadata(
    record_id: str,
    kind: str,
    path: Path,
    pages: list[dict],
) -> dict:
    return {
        "document_id": f"{record_id}-{kind}",
        "original_filename": path.name,
        "page_count": len(pages),
        "pages": pages,
    }


def run_evaluation(dataset_path: Path) -> dict:
    """Run OCR and structured extraction for every labeled document pair."""

    dataset_path = dataset_path.resolve()
    records = _read_dataset(dataset_path)
    prediction_records = []

    for record in records:
        record_id = record["record_id"]
        started = time.perf_counter()
        try:
            cmr_bytes, cmr_path = _load_pdf(dataset_path, record["cmr_pdf"])
            invoice_bytes, invoice_path = _load_pdf(
                dataset_path,
                record["invoice_pdf"],
            )

            cmr_pages = extract_pdf_pages(cmr_bytes, include_cmr_fields=True)
            invoice_pages = extract_pdf_pages(
                invoice_bytes,
                include_cmr_fields=False,
            )
            cmr_document = _document_metadata(
                record_id,
                "cmr",
                cmr_path,
                cmr_pages,
            )
            invoice_document = _document_metadata(
                record_id,
                "invoice",
                invoice_path,
                invoice_pages,
            )

            cmr_text = _combine_pages(cmr_pages)
            invoice_text = _combine_pages(invoice_pages)
            if not cmr_text.strip() or not invoice_text.strip():
                raise ValueError("OCR did not return text for both PDFs.")

            specialized_fields = [
                {
                    "page": page["page"],
                    "field_name": field_name,
                    **field_data,
                }
                for page in cmr_pages
                for field_name, field_data in page.get("cmr_fields", {}).items()
            ]

            cmr_data = extract_cmr_fields(cmr_text, specialized_fields)
            invoice_data = extract_invoice_fields(invoice_text)
            comparisons = compare_cmr_and_invoice(
                cmr_data,
                invoice_data,
                cmr_document,
                invoice_document,
            )
        except Exception as exc:
            raise RuntimeError(
                f"Evaluation failed for record {record_id}: {exc}"
            ) from exc

        latency_ms = (time.perf_counter() - started) * 1000
        prediction_records.append({
            "record_id": record_id,
            "expected": record["expected"],
            "prediction": {
                "cmr": cmr_data.model_dump(mode="json"),
                "invoice": invoice_data.model_dump(mode="json"),
                "comparisons": [
                    comparison.model_dump(mode="json")
                    for comparison in comparisons
                ],
            },
            "latency_ms": latency_ms,
        })

    return {
        "dataset": dataset_path.name,
        "model": MODEL_NAME,
        "metrics": evaluate_prediction_records(prediction_records),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate CMR/invoice extraction against labeled PDF pairs."
    )
    parser.add_argument(
        "--dataset",
        required=True,
        type=Path,
        help="JSONL labels file; PDF paths are relative to this file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON report path. Defaults to stdout.",
    )
    args = parser.parse_args()

    report = run_evaluation(args.dataset)
    serialized = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
        print(f"Evaluation report written to {args.output}")
    else:
        print(serialized)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        sys.exit(1)
