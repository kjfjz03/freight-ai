
import os
import json
import unicodedata

from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema
from backend.app.schemas.shipment import (
    DiscrepancyExplanation,
    DiscrepancyExplanationResponse,
    FieldComparison,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")

MODEL_NAME = "gemini-3.5-flash-lite"
SchemaT = TypeVar("SchemaT", bound=BaseModel)


def _extract_with_schema(prompt: str, schema: type[SchemaT]) -> SchemaT:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.1,
        ),
    )

    if response.parsed is not None:
        return schema.model_validate(response.parsed)

    if response.text:
        return schema.model_validate_json(response.text)

    raise ValueError("Gemini returned an empty response.")


def extract_cmr_fields(
    ocr_text: str,
    specialized_fields: list[dict] | None = None,
) -> CMRSchema:
    """
    Extract structured CMR information using:
    1. Full-page OCR
    2. Specialized CMR field OCR
    """

    if not ocr_text or not ocr_text.strip():
        raise ValueError("OCR text cannot be empty.")

    specialized_evidence = json.dumps(
        specialized_fields or [],
        ensure_ascii=False,
        indent=2,
    )

    prompt = f"""
    You are an expert in international road freight documentation.

    Extract structured information from this CMR consignment note.

    SOURCE 1: FULL-PAGE OCR
    ----------------------
    {ocr_text}

    SOURCE 2: SPECIALIZED FIELD OCR
    ------------------------------
    {specialized_evidence}

    EXTRACTION RULES:

    1. Extract only information supported by the document.
    2. Never invent or assume missing information.
    3. Use null for missing or unreadable fields.
    4. Extract the CMR/consignment note number into cmr_number.
    5. Convert dates to YYYY-MM-DD when possible.
    6. Convert gross weight to kilograms.
    7. Preserve company names, addresses and registration numbers.
    8. Pay attention to sender, consignee and carrier details.
    9. The document may contain OCR errors. Use context carefully.
    10. Extract the truck or tractor plate into vehicle_registration and the
       trailer plate into trailer_registration. Never substitute one for the
       other.

    GROSS WEIGHT INSTRUCTIONS:

    - CMR box 11 contains the gross weight.
    - Give particular attention to specialized OCR evidence
      identifying box 11.
    - Use the specialized OCR as additional evidence.
    - Normalize spaces and thousands separators in numbers.
      For example, "24 500 kg" means 24500 kg.
    - Do not remove leading digits or truncate numbers.
    - If the sources conflict or the value is genuinely unclear,
      do not guess.

    Return data matching the provided CMR schema.
    """

    return _extract_with_schema(prompt, CMRSchema)


def extract_invoice_fields(ocr_text: str) -> InvoiceSchema:
    """Extract typed invoice fields from OCR text."""

    if not ocr_text or not ocr_text.strip():
        raise ValueError("OCR text cannot be empty.")

    prompt = f"""
    You extract factual information from freight and transport invoices.

    Extract only information explicitly supported by this OCR text.
    Return null for missing or unreadable values. Do not infer parties or
    amounts from context. Keep commercial, billing, and transport roles
    separate:
    - seller_name: seller/vendor/supplier, or sender/consignor when the
      invoice uses those labels for the company issuing the goods or service
    - buyer_name: buyer/purchaser/"sold to"
    - bill_to_name: the explicitly labeled billing recipient
    - shipper_name: the explicitly labeled shipper/consignor
    - ship_to_name: the explicitly labeled "ship to", "deliver to",
      consignee, or receiver
    Do not use buyer, bill-to, or seller as a fallback for ship_to_name or
    shipper_name. If a transport role is not explicitly identified, return
    null for it.
    For comparison with a CMR, seller_name is the invoice-side counterpart of
    the CMR sender. Do not copy it to shipper_name unless the invoice also
    explicitly identifies that company as the shipper/consignor.
    Extract a CMR/consignment note number into cmr_number when the invoice
    explicitly includes one; do not use the invoice number for this field.
    Extract the truck or tractor plate into vehicle_registration and the
    trailer plate into trailer_registration when explicitly shown. Never
    substitute one for the other.
    Normalize dates to YYYY-MM-DD. Convert gross weight to kilograms only
    when the document states a weight. Preserve the invoice currency and
    total amount as separate values; do not calculate missing totals.

    INVOICE OCR:
    ------------
    {ocr_text}
    """

    return _extract_with_schema(prompt, InvoiceSchema)


def explain_discrepancies(
    comparisons: list[FieldComparison],
) -> dict[str, DiscrepancyExplanation]:
    """Generate evidence-grounded explanations for confirmed mismatches."""

    mismatches = [
        comparison
        for comparison in comparisons
        if comparison.status == "mismatch"
    ]
    if not mismatches:
        return {}

    evidence = [
        {
            "field": comparison.field,
            "unit": comparison.unit,
            "difference": comparison.difference,
            "cmr": {
                "filename": comparison.cmr.filename,
                "page": comparison.cmr.page,
                "value": comparison.cmr.value,
                "ocr_evidence": comparison.cmr.evidence,
            },
            "invoice": {
                "filename": comparison.invoice.filename,
                "page": comparison.invoice.page,
                "value": comparison.invoice.value,
                "ocr_evidence": comparison.invoice.evidence,
            },
        }
        for comparison in mismatches
    ]
    prompt = f"""
    Explain the following confirmed field mismatches between a CMR and an
    invoice. Use only the supplied extracted values and OCR evidence.

    Return exactly one short explanation per supplied field. State only what
    each document says and include the numeric difference when provided. Do
    not decide which document is correct, infer a cause, recommend external
    records, or add facts that are not in the evidence. Refer to the supplied
    page numbers when available. Write for a freight operations reviewer.

    MISMATCHES:
    {json.dumps(evidence, ensure_ascii=False, indent=2)}
    """

    response = _extract_with_schema(prompt, DiscrepancyExplanationResponse)
    generated_explanations = {
        explanation.field: explanation
        for explanation in response.explanations
    }
    expected_fields = {comparison.field for comparison in mismatches}
    if (
        len(generated_explanations) != len(response.explanations)
        or set(generated_explanations) != expected_fields
    ):
        raise ValueError(
            "Gemini returned explanations that do not match the discrepancy fields."
        )

    explanations = {}
    for comparison in mismatches:
        generated = generated_explanations[comparison.field]
        normalized_summary = _normalize_explanation_text(generated.summary)
        required_values = (
            comparison.cmr.value,
            comparison.invoice.value,
            comparison.difference,
        )
        if any(
            value is not None
            and _normalize_explanation_text(value) not in normalized_summary
            for value in required_values
        ):
            raise ValueError(
                f"Gemini explanation for {comparison.field} omitted a compared value."
            )

        explanations[comparison.field] = DiscrepancyExplanation(
            field=comparison.field,
            summary=generated.summary,
        )

    return explanations


def _normalize_explanation_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())
