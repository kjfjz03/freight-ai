import logging
import time
import uuid
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, TypeVar

from backend.app.services.document_service import process_pdf
from backend.app.services.extraction_service import (
    extract_cmr_fields,
    extract_invoice_fields,
    explain_discrepancies,
)
from backend.app.services.shipment_validation_service import (
    build_shipment_validation,
    compare_cmr_and_invoice,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
ResultT = TypeVar("ResultT")


@contextmanager
def _timed_stage(comparison_id: str, stage: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        duration_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "shipment_comparison job_id=%s stage=%s duration_ms=%.2f",
            comparison_id,
            stage,
            duration_ms,
        )


def _run_timed_stage(
    comparison_id: str,
    stage: str,
    operation: Callable[..., ResultT],
    *args,
    **kwargs,
) -> ResultT:
    with _timed_stage(comparison_id, stage):
        return operation(*args, **kwargs)


def compare_shipment_pair(
    cmr_bytes: bytes,
    cmr_filename: str,
    invoice_bytes: bytes,
    invoice_filename: str,
    job_id: str | None = None,
) -> dict:
    comparison_id = str(uuid.uuid4())
    log_id = job_id or comparison_id
    started = time.perf_counter()
    logger.info("shipment_comparison job_id=%s event=started", log_id)

    with _timed_stage(log_id, "process_cmr_pdf"):
        cmr_document = process_pdf(
            file_bytes=cmr_bytes,
            original_filename=cmr_filename,
        )
    with _timed_stage(log_id, "process_invoice_pdf"):
        invoice_document = process_pdf(
            file_bytes=invoice_bytes,
            original_filename=invoice_filename,
            include_cmr_fields=False,
        )

    cmr_ocr_text = _document_ocr_text(cmr_document)
    invoice_ocr_text = _document_ocr_text(invoice_document)
    if not cmr_ocr_text.strip() or not invoice_ocr_text.strip():
        raise ValueError("Readable text is required in both documents.")

    specialized_fields = [
        {
            "page": page["page"],
            "field_name": field_name,
            **field_data,
        }
        for page in cmr_document["pages"]
        for field_name, field_data in page.get("cmr_fields", {}).items()
    ]

    with _timed_stage(log_id, "extract_fields_parallel"):
        with ThreadPoolExecutor(max_workers=2) as executor:
            cmr_future = executor.submit(
                _run_timed_stage,
                log_id,
                "extract_cmr_fields",
                extract_cmr_fields,
                ocr_text=cmr_ocr_text,
                specialized_fields=specialized_fields,
            )
            invoice_future = executor.submit(
                _run_timed_stage,
                log_id,
                "extract_invoice_fields",
                extract_invoice_fields,
                invoice_ocr_text,
            )
            cmr_data = cmr_future.result()
            invoice_data = invoice_future.result()

    with _timed_stage(log_id, "compare_fields"):
        comparisons = compare_cmr_and_invoice(
            cmr_data=cmr_data,
            invoice_data=invoice_data,
            cmr_document=cmr_document,
            invoice_document=invoice_document,
        )

    mismatches = [
        comparison
        for comparison in comparisons
        if comparison.status == "mismatch"
    ]
    if mismatches:
        try:
            with _timed_stage(log_id, "explain_discrepancies"):
                explanations = explain_discrepancies(comparisons)
            for comparison in mismatches:
                comparison.explanation = explanations[comparison.field]
        except Exception:
            logger.exception("Could not explain shipment discrepancies")
            for comparison in mismatches:
                comparison.explanation_error = (
                    "AI explanation unavailable. Review the cited documents."
                )

    logger.info(
        "shipment_comparison job_id=%s stage=total duration_ms=%.2f",
        log_id,
        (time.perf_counter() - started) * 1000,
    )

    return {
        "shipment_id": comparison_id,
        "documents": {
            "cmr": {
                "document_id": cmr_document["document_id"],
                "original_filename": cmr_document["original_filename"],
                "page_count": cmr_document["page_count"],
            },
            "invoice": {
                "document_id": invoice_document["document_id"],
                "original_filename": invoice_document["original_filename"],
                "page_count": invoice_document["page_count"],
            },
        },
        "cmr": cmr_data.model_dump(mode="json"),
        "invoice": invoice_data.model_dump(mode="json"),
        "comparisons": [
            comparison.model_dump(mode="json")
            for comparison in comparisons
        ],
        "validation": build_shipment_validation(comparisons),
    }


def _document_ocr_text(document: dict) -> str:
    return "\n\n".join(
        f"--- PAGE {page['page']} ---\n{page['text']}"
        for page in document["pages"]
    )
