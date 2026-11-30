import json
from decimal import Decimal

from backend.app.evaluation.metrics import evaluate_prediction_records
from backend.app.evaluation import run as evaluation_run
from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema


def _comparison(field, status, supported=True):
    return {
        "field": field,
        "status": status,
        "cmr": {"value": "value", "supported_by_ocr": supported},
        "invoice": {"value": "value", "supported_by_ocr": supported},
    }


def test_evaluation_metrics_report_accuracy_discrepancies_evidence_and_latency():
    records = [
        {
            "record_id": "pair-a",
            "expected": {
                "cmr": {"sender_name": "ACME GmbH", "gross_weight_kg": "12400"},
                "invoice": {"shipper_name": "ACME GmbH", "gross_weight_kg": "12900"},
                "discrepancies": ["gross_weight_kg"],
            },
            "prediction": {
                "cmr": {"sender_name": "Acme-GmbH", "gross_weight_kg": "12400.0"},
                "invoice": {"shipper_name": "ACME GmbH", "gross_weight_kg": "12900"},
                "comparisons": [
                    _comparison("shipper", "match"),
                    _comparison("gross_weight_kg", "mismatch"),
                ],
            },
            "latency_ms": 1000,
        },
        {
            "record_id": "pair-b",
            "expected": {
                "cmr": {"sender_name": "Beta Inc", "gross_weight_kg": "10000"},
                "invoice": {"shipper_name": "Beta Inc", "gross_weight_kg": "10000"},
                "discrepancies": [],
            },
            "prediction": {
                "cmr": {"sender_name": "Beta Inc", "gross_weight_kg": "10000"},
                "invoice": {"shipper_name": "Gamma Inc", "gross_weight_kg": "10000"},
                "comparisons": [
                    {
                        **_comparison("shipper", "mismatch"),
                        "invoice": {"value": "Gamma Inc", "supported_by_ocr": False},
                    },
                    _comparison("gross_weight_kg", "match"),
                ],
            },
            "latency_ms": 3000,
        },
    ]

    metrics = evaluate_prediction_records(records)

    assert metrics["field_extraction"]["accuracy"] == 0.875
    assert metrics["discrepancies"]["precision"] == 0.5
    assert metrics["discrepancies"]["recall"] == 1.0
    assert metrics["discrepancies"]["f1"] == 0.6667
    assert metrics["evidence"]["support_rate"] == 0.875
    assert metrics["latency_ms"] == {
        "mean": 2000.0,
        "p95": 3000.0,
        "samples": 2,
    }


def test_runner_scores_labeled_pdf_pair_without_saving_documents(tmp_path, monkeypatch):
    documents_dir = tmp_path / "documents"
    documents_dir.mkdir()
    (documents_dir / "cmr.pdf").write_bytes(b"%PDF-cmr")
    (documents_dir / "invoice.pdf").write_bytes(b"%PDF-invoice")

    dataset_path = tmp_path / "labels.jsonl"
    dataset_path.write_text(
        json.dumps({
            "record_id": "sample-1",
            "cmr_pdf": "documents/cmr.pdf",
            "invoice_pdf": "documents/invoice.pdf",
            "expected": {
                "cmr": {
                    "sender_name": "ACME GmbH",
                    "gross_weight_kg": "12400",
                },
                "invoice": {
                    "shipper_name": "ACME GmbH",
                    "gross_weight_kg": "12400",
                },
                "discrepancies": [],
            },
        }),
        encoding="utf-8",
    )

    def fake_extract_pdf_pages(file_bytes, include_cmr_fields=True):
        if include_cmr_fields:
            return [{
                "page": 1,
                "text": "Shipper: ACME GmbH\nGross weight: 12 400 kg",
                "cmr_fields": {},
            }]
        return [{
            "page": 1,
            "text": "Shipper: ACME GmbH\nGross weight: 12 400 kg",
            "cmr_fields": {},
        }]

    monkeypatch.setattr(
        evaluation_run,
        "extract_pdf_pages",
        fake_extract_pdf_pages,
    )
    monkeypatch.setattr(
        evaluation_run,
        "extract_cmr_fields",
        lambda *_: CMRSchema(
            sender_name="ACME GmbH",
            gross_weight_kg=Decimal("12400"),
        ),
    )
    monkeypatch.setattr(
        evaluation_run,
        "extract_invoice_fields",
        lambda _: InvoiceSchema(
            shipper_name="ACME GmbH",
            gross_weight_kg=Decimal("12400"),
        ),
    )

    report = evaluation_run.run_evaluation(dataset_path)

    assert report["metrics"]["documents_evaluated"] == 1
    assert report["metrics"]["field_extraction"]["accuracy"] == 1.0
    assert report["metrics"]["discrepancies"]["precision"] is None
    assert report["metrics"]["discrepancies"]["recall"] is None
    assert report["metrics"]["evidence"]["support_rate"] == 1.0
    assert not list(tmp_path.glob("*.pdf"))
