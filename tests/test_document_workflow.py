from decimal import Decimal

from fastapi.testclient import TestClient

from backend.app import main
from backend.app.schemas.cmr import CMRSchema
from backend.app.services.validation_service import build_field_metadata


def test_field_metadata_cites_specialized_ocr_and_flags_disagreement():
    metadata = build_field_metadata(
        CMRSchema(gross_weight_kg=Decimal("12400")),
        [
            {
                "field": "gross_weight_kg",
                "page": 2,
                "text": "12 900 kg",
                "detected_weight_kg": "12900",
                "confidence": 92.0,
            }
        ],
    )

    weight = metadata["gross_weight_kg"]
    assert weight["page"] == 2
    assert weight["evidence"] == "12 900 kg"
    assert weight["evidence_weight_kg"] == "12900"
    assert weight["status"] == "needs_review"
    assert weight["requires_review"] is True


def test_extract_cmr_endpoint_returns_cited_validation_results(monkeypatch):
    monkeypatch.setattr(
        main,
        "process_pdf",
        lambda **_: {
            "document_id": "doc-123",
            "original_filename": "cmr.pdf",
            "page_count": 1,
            "total_characters": 33,
            "pages": [
                {
                    "page": 1,
                    "text": "CMR gross weight 12 900 kg",
                    "cmr_fields": {
                        "gross_weight": {
                            "field": "gross_weight_kg",
                            "text": "12 900 kg",
                            "detected_weight_kg": "12900",
                            "confidence": 92.0,
                            "preprocessing": "contrast_3x",
                            "selection_reason": "weight_consensus",
                        }
                    },
                }
            ],
        },
    )
    monkeypatch.setattr(
        main,
        "extract_cmr_fields",
        lambda **_: CMRSchema(gross_weight_kg=Decimal("12400")),
    )

    response = TestClient(main.app).post(
        "/documents/extract-cmr",
        files={"file": ("cmr.pdf", b"%PDF-test", "application/pdf")},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["cmr"]["gross_weight_kg"] == "12400"
    assert result["field_metadata"]["gross_weight_kg"]["page"] == 1
    assert result["field_metadata"]["gross_weight_kg"]["evidence"] == "12 900 kg"
    assert result["validation"] == {
        "status": "needs_review",
        "fields_requiring_review": ["gross_weight_kg"],
    }


def test_extract_cmr_endpoint_rejects_oversized_pdf(monkeypatch):
    monkeypatch.setattr(
        main,
        "process_pdf",
        lambda **_: (_ for _ in ()).throw(AssertionError("should not process")),
    )

    response = TestClient(main.app).post(
        "/documents/extract-cmr",
        files={
            "file": (
                "cmr.pdf",
                b"%PDF-" + b"0" * (10 * 1024 * 1024 + 1),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
