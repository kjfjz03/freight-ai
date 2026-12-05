import unicodedata
from decimal import Decimal

from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema
from backend.app.schemas.shipment import (
    ComparisonEvidence,
    FieldComparison,
)
from backend.app.services.validation_service import _parse_weight_from_evidence


_COMPARABLE_FIELDS = (
    ("cmr_number", "cmr_number", "cmr_number", None),
    ("shipper", "sender_name", "shipper_name", None),
    ("receiver", "consignee_name", "ship_to_name", None),
    ("gross_weight_kg", "gross_weight_kg", "gross_weight_kg", "kg"),
    (
        "vehicle_registration",
        "vehicle_registration",
        "vehicle_registration",
        None,
    ),
    (
        "trailer_registration",
        "trailer_registration",
        "trailer_registration",
        None,
    ),
)


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _find_evidence(
    document: dict,
    value: str | Decimal | None,
    field: str,
) -> tuple[int | None, str | None, bool]:
    if value is None:
        return None, None, False

    value_text = str(value)
    normalized_value = _normalize_text(value_text)

    for page in document.get("pages", []):
        for line in page.get("text", "").splitlines():
            if field == "gross_weight_kg":
                line_weight = _parse_weight_from_evidence(line)
                value_found = (
                    line_weight is not None
                    and line_weight == Decimal(value_text)
                )
            else:
                normalized_line = _normalize_text(line)
                value_found = bool(
                    normalized_value and normalized_value in normalized_line
                )

            if value_found:
                return page["page"], line.strip(), True

    return None, None, False


def _build_evidence(
    document: dict,
    field: str,
    value: str | Decimal | None,
) -> ComparisonEvidence:
    page, evidence, supported = _find_evidence(document, value, field)
    return ComparisonEvidence(
        value=str(value) if value is not None else None,
        document_id=document["document_id"],
        filename=document["original_filename"],
        page=page,
        evidence=evidence,
        supported_by_ocr=supported,
    )


def _compare_values(
    cmr_value: str | Decimal | None,
    invoice_value: str | Decimal | None,
    is_weight: bool,
) -> bool:
    if is_weight:
        return Decimal(str(cmr_value)) == Decimal(str(invoice_value))

    return _normalize_text(str(cmr_value)) == _normalize_text(str(invoice_value))


def compare_cmr_and_invoice(
    cmr_data: CMRSchema,
    invoice_data: InvoiceSchema,
    cmr_document: dict,
    invoice_document: dict,
) -> list[FieldComparison]:
    comparisons = []

    for field, cmr_field, invoice_field, unit in _COMPARABLE_FIELDS:
        cmr_value = getattr(cmr_data, cmr_field)
        if field == "shipper" and invoice_data.seller_name:
            invoice_field = "seller_name"
        invoice_value = getattr(invoice_data, invoice_field)
        if field in {
            "cmr_number",
            "vehicle_registration",
            "trailer_registration",
        } and not cmr_value and not invoice_value:
            continue

        cmr_evidence = _build_evidence(cmr_document, cmr_field, cmr_value)
        invoice_evidence = _build_evidence(
            invoice_document,
            invoice_field,
            invoice_value,
        )

        review_reason = None
        difference = None

        if cmr_value is None or invoice_value is None:
            status = "needs_review"
            review_reason = "A comparable field is missing from one or both documents."
        elif not cmr_evidence.supported_by_ocr or not invoice_evidence.supported_by_ocr:
            status = "needs_review"
            review_reason = "Could not locate one or both extracted values in page OCR."
        elif _compare_values(cmr_value, invoice_value, is_weight=unit == "kg"):
            status = "match"
        else:
            status = "mismatch"
            if unit == "kg":
                difference = str(
                    abs(Decimal(str(cmr_value)) - Decimal(str(invoice_value)))
                )

        comparisons.append(
            FieldComparison(
                field=field,
                cmr_field=cmr_field,
                invoice_field=invoice_field,
                status=status,
                cmr=cmr_evidence,
                invoice=invoice_evidence,
                difference=difference,
                unit=unit,
                review_reason=review_reason,
            )
        )

    return comparisons


def build_shipment_validation(comparisons: list[FieldComparison]) -> dict:
    discrepancies = [
        comparison.field
        for comparison in comparisons
        if comparison.status == "mismatch"
    ]
    review_fields = [
        comparison.field
        for comparison in comparisons
        if comparison.status == "needs_review"
    ]

    if review_fields:
        status = "needs_review"
    elif discrepancies:
        status = "discrepancy_detected"
    else:
        status = "passed"

    return {
        "status": status,
        "fields_with_discrepancies": discrepancies,
        "fields_requiring_review": review_fields,
    }
