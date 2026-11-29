
import re
from decimal import Decimal, InvalidOperation


MIN_OCR_CONFIDENCE = 70.0


def _parse_weight_from_evidence(text: str) -> Decimal | None:
    """
    Extract a weight expressed in kg from OCR evidence.
    Handles values such as:
    24 500 kg
    24.500 kg
    24,500 kg
    """

    match = re.search(
        r"(\d[\d\s.,]*?)\s*kg\b",
        text,
        re.IGNORECASE
    )

    if not match:
        return None

    number = match.group(1).replace(" ", "")

    # Treat a single separator followed by three digits
    # as a thousands separator.
    if "," in number and "." in number:
        last_separator = max(number.rfind(","), number.rfind("."))
        decimal_part = number[last_separator + 1:]

        if len(decimal_part) == 3:
            number = number.replace(",", "").replace(".", "")
        else:
            number = number[:last_separator].replace(",", "").replace(".", "") + "." + decimal_part

    elif "," in number or "." in number:
        separator = "," if "," in number else "."
        parts = number.split(separator)

        if len(parts) == 2 and len(parts[1]) == 3:
            number = "".join(parts)
        elif len(parts) == 2:
            number = parts[0] + "." + parts[1]
        else:
            number = "".join(parts)

    try:
        return Decimal(number)
    except InvalidOperation:
        return None


def build_field_metadata(
    cmr_data,
    specialized_fields: list[dict] | None = None,
) -> dict:
    """
    Build evidence and validation metadata for extracted CMR fields.

    OCR confidence is kept separate from extraction correctness.
    """

    specialized_fields = specialized_fields or []

    # Locate specialized gross-weight evidence.
    weight_evidence = next(
        (
            field
            for field in specialized_fields
            if field.get("field") == "gross_weight_kg"
            or field.get("field_name") == "gross_weight"
        ),
        None
    )

    if weight_evidence is None:
        return {
            "gross_weight_kg": {
                "value": (
                    str(cmr_data.gross_weight_kg)
                    if cmr_data.gross_weight_kg is not None
                    else None
                ),
                "source": "unavailable",
                "page": None,
                "evidence": None,
                "ocr_confidence": None,
                "evidence_matches": False,
                "status": "needs_review",
                "requires_review": True,
                "review_reasons": [
                    "Specialized gross-weight OCR evidence is missing."
                ]
            }
        }

    evidence_text = weight_evidence.get("text", "")

    confidence = weight_evidence.get("confidence")

    extracted_weight = cmr_data.gross_weight_kg

    evidence_weight_value = weight_evidence.get("detected_weight_kg")
    evidence_weight = (
        Decimal(evidence_weight_value)
        if evidence_weight_value is not None
        else _parse_weight_from_evidence(evidence_text)
    )

    evidence_matches = (
        extracted_weight is not None
        and evidence_weight is not None
        and extracted_weight == evidence_weight
    )

    review_reasons = []

    if extracted_weight is None:
        review_reasons.append("Gross weight was not extracted.")

    if evidence_weight is None:
        review_reasons.append("Could not parse gross weight from OCR evidence.")

    elif not evidence_matches:
        review_reasons.append(
            "Extracted gross weight conflicts with specialized OCR evidence."
        )

    if confidence is None:
        review_reasons.append("OCR confidence is unavailable.")

    elif float(confidence) < MIN_OCR_CONFIDENCE:
        review_reasons.append(
            "OCR confidence is below the review threshold."
        )

    return {
        "gross_weight_kg": {
            "value": str(extracted_weight) if extracted_weight is not None else None,
            "source": "specialized_ocr",
            "page": weight_evidence.get("page"),
            "evidence": evidence_text,
            "ocr_confidence": confidence,
            "preprocessing": weight_evidence.get("preprocessing"),
            "selection_reason": weight_evidence.get("selection_reason"),
            "evidence_weight_kg": (
                str(evidence_weight)
                if evidence_weight is not None
                else None
            ),
            "evidence_matches": evidence_matches,
            "status": "needs_review" if review_reasons else "passed",
            "requires_review": len(review_reasons) > 0,
            "review_reasons": review_reasons
        }
    }
