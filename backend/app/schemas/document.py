from typing import Literal

from pydantic import BaseModel

from backend.app.schemas.cmr import CMRSchema


class FieldMetadata(BaseModel):
    value: str | None
    source: str
    page: int | None
    evidence: str | None
    ocr_confidence: float | None
    preprocessing: str | None = None
    selection_reason: str | None = None
    evidence_weight_kg: str | None = None
    evidence_matches: bool
    status: Literal["passed", "needs_review"]
    requires_review: bool
    review_reasons: list[str]


class WorkflowValidation(BaseModel):
    status: Literal["passed", "needs_review"]
    fields_requiring_review: list[str]


class CMRExtractionResponse(BaseModel):
    document_id: str
    original_filename: str
    page_count: int
    ocr_characters: int
    specialized_fields_detected: int
    cmr: CMRSchema
    field_metadata: dict[str, FieldMetadata]
    validation: WorkflowValidation
