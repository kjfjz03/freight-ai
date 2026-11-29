import uuid
import logging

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


def compare_shipment_pair(
    cmr_bytes: bytes,
    cmr_filename: str,
    invoice_bytes: bytes,
    invoice_filename: str,
) -> dict:
    cmr_document = process_pdf(
        file_bytes=cmr_bytes,
        original_filename=cmr_filename,
    )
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

    cmr_data = extract_cmr_fields(
        ocr_text=cmr_ocr_text,
        specialized_fields=specialized_fields,
    )
    invoice_data = extract_invoice_fields(invoice_ocr_text)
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
            explanations = explain_discrepancies(comparisons)
            for comparison in mismatches:
                comparison.explanation = explanations[comparison.field]
        except Exception:
            logger.exception("Could not explain shipment discrepancies")
            for comparison in mismatches:
                comparison.explanation_error = (
                    "AI explanation unavailable. Review the cited documents."
                )

    return {
        "shipment_id": str(uuid.uuid4()),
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
