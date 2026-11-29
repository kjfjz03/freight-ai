from typing import Literal

from pydantic import BaseModel, Field

from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema


class ShipmentDocument(BaseModel):
    document_id: str
    original_filename: str
    page_count: int


class ComparisonEvidence(BaseModel):
    value: str | None
    document_id: str
    filename: str
    page: int | None
    evidence: str | None
    supported_by_ocr: bool


class DiscrepancyExplanation(BaseModel):
    field: str
    summary: str = Field(min_length=1, max_length=500)
    recommended_action: str = (
        "Verify the conflicting values against the original documents before processing."
    )


class GeneratedDiscrepancyExplanation(BaseModel):
    field: str
    summary: str = Field(min_length=1, max_length=500)


class DiscrepancyExplanationResponse(BaseModel):
    explanations: list[GeneratedDiscrepancyExplanation]


class FieldComparison(BaseModel):
    field: str
    cmr_field: str
    invoice_field: str
    status: Literal["match", "mismatch", "needs_review"]
    cmr: ComparisonEvidence
    invoice: ComparisonEvidence
    difference: str | None = None
    unit: str | None = None
    review_reason: str | None = None
    explanation: DiscrepancyExplanation | None = None
    explanation_error: str | None = None


class ShipmentValidation(BaseModel):
    status: Literal["passed", "discrepancy_detected", "needs_review"]
    fields_with_discrepancies: list[str]
    fields_requiring_review: list[str]


class ShipmentComparisonResponse(BaseModel):
    shipment_id: str
    documents: dict[str, ShipmentDocument]
    cmr: CMRSchema
    invoice: InvoiceSchema
    comparisons: list[FieldComparison]
    validation: ShipmentValidation


class ShipmentComparisonJob(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "completed", "failed"]
    result: ShipmentComparisonResponse | None = None
    error: str | None = None
