import pytest

from backend.app.schemas.shipment import (
    ComparisonEvidence,
    DiscrepancyExplanationResponse,
    FieldComparison,
    GeneratedDiscrepancyExplanation,
)
from backend.app.services import extraction_service


def _comparison(status):
    evidence = ComparisonEvidence(
        value="12,400 kg",
        document_id="doc-1",
        filename="cmr.pdf",
        page=1,
        evidence="Gross weight: 12,400 kg",
        supported_by_ocr=True,
    )
    invoice_evidence = ComparisonEvidence(
        value="12,900 kg",
        document_id="doc-2",
        filename="invoice.pdf",
        page=2,
        evidence="Gross weight: 12,900 kg",
        supported_by_ocr=True,
    )
    return FieldComparison(
        field="gross_weight_kg",
        cmr_field="gross_weight_kg",
        invoice_field="gross_weight_kg",
        status=status,
        cmr=evidence,
        invoice=invoice_evidence,
        difference="500",
        unit="kg",
    )


def test_explanation_is_grounded_in_both_source_evidence(monkeypatch):
    def fake_extract(prompt, schema):
        assert "Gross weight: 12,400 kg" in prompt
        assert "Gross weight: 12,900 kg" in prompt
        assert "500" in prompt
        assert schema is DiscrepancyExplanationResponse
        return DiscrepancyExplanationResponse(
            explanations=[
                GeneratedDiscrepancyExplanation(
                    field="gross_weight_kg",
                    summary=(
                        "The CMR shows 12,400 kg and the invoice shows "
                        "12,900 kg, a difference of 500 kg."
                    ),
                )
            ]
        )

    monkeypatch.setattr(extraction_service, "_extract_with_schema", fake_extract)

    explanations = extraction_service.explain_discrepancies([
        _comparison("mismatch"),
    ])

    assert explanations["gross_weight_kg"].recommended_action.startswith("Verify")


def test_explanation_is_not_requested_for_matches(monkeypatch):
    def fail_if_called(*_args, **_kwargs):
        pytest.fail("A matching field should not invoke Gemini.")

    monkeypatch.setattr(extraction_service, "_extract_with_schema", fail_if_called)

    assert extraction_service.explain_discrepancies([_comparison("match")]) == {}


def test_explanation_rejects_fields_not_in_the_discrepancy_input(monkeypatch):
    monkeypatch.setattr(
        extraction_service,
        "_extract_with_schema",
        lambda *_: DiscrepancyExplanationResponse(
            explanations=[
                GeneratedDiscrepancyExplanation(
                    field="receiver",
                    summary="Unexpected field.",
                )
            ]
        ),
    )

    with pytest.raises(ValueError, match="do not match the discrepancy fields"):
        extraction_service.explain_discrepancies([_comparison("mismatch")])


def test_explanation_rejects_summary_that_omits_a_compared_value(monkeypatch):
    monkeypatch.setattr(
        extraction_service,
        "_extract_with_schema",
        lambda *_: DiscrepancyExplanationResponse(
            explanations=[
                GeneratedDiscrepancyExplanation(
                    field="gross_weight_kg",
                    summary="The documents list different gross weights.",
                )
            ]
        ),
    )

    with pytest.raises(ValueError, match="omitted a compared value"):
        extraction_service.explain_discrepancies([_comparison("mismatch")])
