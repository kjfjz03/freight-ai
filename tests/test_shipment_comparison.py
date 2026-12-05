import time
import time
from io import StringIO
from threading import Barrier
from decimal import Decimal

import fitz
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.schemas.cmr import CMRSchema
from backend.app.schemas.invoice import InvoiceSchema
from backend.app.schemas.shipment import DiscrepancyExplanation
from backend.app.services import shipment_comparison_service
from backend.app.services import shipment_job_service
from backend.app.services.shipment_validation_service import compare_cmr_and_invoice


def _document(document_id, filename, text):
    return {
        "document_id": document_id,
        "original_filename": filename,
        "page_count": 1,
        "pages": [{"page": 1, "text": text, "cmr_fields": {}}],
    }


def test_comparison_flags_weight_difference_and_cites_both_pages():
    cmr_document = _document(
        "cmr-id",
        "cmr.pdf",
        "Shipper: ACME GmbH\nConsignee: North Freight\nGross weight: 12 400 kg",
    )
    invoice_document = _document(
        "invoice-id",
        "invoice.pdf",
        "Shipper: ACME GmbH\nShip to: North Freight\nGross weight: 12 900 kg",
    )

    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(
            sender_name="ACME GmbH",
            consignee_name="North Freight",
            gross_weight_kg=Decimal("12400"),
        ),
        invoice_data=InvoiceSchema(
            shipper_name="ACME GmbH",
            ship_to_name="North Freight",
            gross_weight_kg=Decimal("12900"),
        ),
        cmr_document=cmr_document,
        invoice_document=invoice_document,
    )

    assert [item.status for item in comparisons] == [
        "match",
        "match",
        "mismatch",
    ]
    weight = comparisons[2]
    assert weight.difference == "500"
    assert weight.unit == "kg"
    assert weight.cmr.page == weight.invoice.page == 1
    assert weight.cmr.evidence == "Gross weight: 12 400 kg"


def test_comparison_requires_review_when_value_is_not_in_ocr():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(sender_name="ACME GmbH"),
        invoice_data=InvoiceSchema(seller_name="ACME GmbH"),
        cmr_document=_document("cmr-id", "cmr.pdf", "No party name found"),
        invoice_document=_document("invoice-id", "invoice.pdf", "No party name found"),
    )

    assert comparisons[0].status == "needs_review"
    assert comparisons[0].cmr.supported_by_ocr is False
    assert comparisons[0].invoice.supported_by_ocr is False


def test_comparison_matches_invoice_seller_with_cmr_sender():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(sender_name="ACME GmbH"),
        invoice_data=InvoiceSchema(seller_name="ACME GmbH"),
        cmr_document=_document("cmr-id", "cmr.pdf", "Sender: ACME GmbH"),
        invoice_document=_document("invoice-id", "invoice.pdf", "Seller: ACME GmbH"),
    )

    shipper = comparisons[0]
    assert shipper.status == "match"
    assert shipper.invoice_field == "seller_name"
    assert shipper.invoice.evidence == "Seller: ACME GmbH"


def test_buyer_is_not_used_as_receiver_without_ship_to():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(consignee_name="Actual Receiver Ltd"),
        invoice_data=InvoiceSchema(buyer_name="Commercial Buyer Ltd"),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Consignee: Actual Receiver Ltd",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "Sold to: Commercial Buyer Ltd",
        ),
    )

    receiver = next(item for item in comparisons if item.field == "receiver")
    assert receiver.status == "needs_review"
    assert receiver.invoice.value is None


def test_receiver_compares_with_explicit_ship_to_not_buyer():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(consignee_name="Actual Receiver Ltd"),
        invoice_data=InvoiceSchema(
            buyer_name="Commercial Buyer Ltd",
            ship_to_name="Actual Receiver Ltd",
        ),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Consignee: Actual Receiver Ltd",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "Sold to: Commercial Buyer Ltd\nShip to: Actual Receiver Ltd",
        ),
    )

    receiver = next(item for item in comparisons if item.field == "receiver")
    assert receiver.status == "match"
    assert receiver.invoice.evidence == "Ship to: Actual Receiver Ltd"


def test_comparison_matches_cmr_number_from_both_documents():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(cmr_number="CMR-2026-041"),
        invoice_data=InvoiceSchema(cmr_number="CMR 2026/041"),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "CMR number: CMR-2026-041",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "CMR reference: CMR 2026/041",
        ),
    )

    cmr_number = comparisons[0]
    assert cmr_number.field == "cmr_number"
    assert cmr_number.status == "match"
    assert cmr_number.cmr.evidence == "CMR number: CMR-2026-041"
    assert cmr_number.invoice.evidence == "CMR reference: CMR 2026/041"


def test_comparison_flags_different_cmr_numbers():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(cmr_number="CMR-2026-041"),
        invoice_data=InvoiceSchema(cmr_number="CMR-2026-042"),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "CMR number: CMR-2026-041",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "CMR reference: CMR-2026-042",
        ),
    )

    assert comparisons[0].field == "cmr_number"
    assert comparisons[0].status == "mismatch"


def test_comparison_reviews_cmr_number_when_only_one_document_has_it():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(cmr_number="CMR-2026-041"),
        invoice_data=InvoiceSchema(),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "CMR number: CMR-2026-041",
        ),
        invoice_document=_document("invoice-id", "invoice.pdf", "No CMR reference"),
    )

    assert comparisons[0].field == "cmr_number"
    assert comparisons[0].status == "needs_review"


def test_comparison_matches_truck_plates_with_formatting_differences():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(vehicle_registration="AB 123-CD"),
        invoice_data=InvoiceSchema(vehicle_registration="AB123 CD"),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Truck registration: AB 123-CD",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "Vehicle registration: AB123 CD",
        ),
    )

    plate = comparisons[-1]
    assert plate.field == "vehicle_registration"
    assert plate.status == "match"
    assert plate.cmr.supported_by_ocr is True
    assert plate.invoice.supported_by_ocr is True


def test_comparison_flags_different_truck_plates():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(vehicle_registration="AB123CD"),
        invoice_data=InvoiceSchema(vehicle_registration="AB123CE"),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Truck registration: AB123CD",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "Vehicle registration: AB123CE",
        ),
    )

    plate = comparisons[-1]
    assert plate.field == "vehicle_registration"
    assert plate.status == "mismatch"
    assert plate.cmr.evidence == "Truck registration: AB123CD"
    assert plate.invoice.evidence == "Vehicle registration: AB123CE"


def test_comparison_reviews_plate_when_present_in_only_one_document():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(vehicle_registration="AB123CD"),
        invoice_data=InvoiceSchema(),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Truck registration: AB123CD",
        ),
        invoice_document=_document("invoice-id", "invoice.pdf", "No plate shown"),
    )

    plate = comparisons[-1]
    assert plate.field == "vehicle_registration"
    assert plate.status == "needs_review"


def test_comparison_matches_trailer_plates_independently_of_truck_plates():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(
            vehicle_registration="TRUCK-041",
            trailer_registration="TRAILER-042",
        ),
        invoice_data=InvoiceSchema(
            vehicle_registration="TRUCK-043",
            trailer_registration="TRAILER 042",
        ),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Truck: TRUCK-041\nTrailer: TRAILER-042",
        ),
        invoice_document=_document(
            "invoice-id",
            "invoice.pdf",
            "Truck: TRUCK-043\nTrailer: TRAILER 042",
        ),
    )

    by_field = {comparison.field: comparison for comparison in comparisons}
    assert by_field["vehicle_registration"].status == "mismatch"
    assert by_field["trailer_registration"].status == "match"
    assert by_field["trailer_registration"].cmr.evidence == "Trailer: TRAILER-042"
    assert by_field["trailer_registration"].invoice.evidence == "Trailer: TRAILER 042"


def test_comparison_reviews_trailer_plate_when_only_one_document_has_it():
    comparisons = compare_cmr_and_invoice(
        cmr_data=CMRSchema(trailer_registration="TRAILER-042"),
        invoice_data=InvoiceSchema(),
        cmr_document=_document(
            "cmr-id",
            "cmr.pdf",
            "Trailer: TRAILER-042",
        ),
        invoice_document=_document("invoice-id", "invoice.pdf", "No trailer shown"),
    )

    trailer = next(
        comparison
        for comparison in comparisons
        if comparison.field == "trailer_registration"
    )
    assert trailer.status == "needs_review"


def test_compare_endpoint_returns_match_and_discrepancy(monkeypatch):
    cmr_evidence = {
        "value": "12400",
        "document_id": "cmr-id",
        "filename": "cmr.pdf",
        "page": 1,
        "evidence": "Gross weight: 12 400 kg",
        "supported_by_ocr": True,
    }
    invoice_evidence = {
        "value": "12900",
        "document_id": "invoice-id",
        "filename": "invoice.pdf",
        "page": 1,
        "evidence": "Gross weight: 12 900 kg",
        "supported_by_ocr": True,
    }
    monkeypatch.setattr(
        shipment_job_service,
        "compare_shipment_pair",
        lambda **_: {
            "shipment_id": "shipment-id",
            "documents": {
                "cmr": {
                    "document_id": "cmr-id",
                    "original_filename": "cmr.pdf",
                    "page_count": 1,
                },
                "invoice": {
                    "document_id": "invoice-id",
                    "original_filename": "invoice.pdf",
                    "page_count": 1,
                },
            },
            "cmr": CMRSchema(gross_weight_kg=Decimal("12400")).model_dump(
                mode="json",
            ),
            "invoice": InvoiceSchema(
                gross_weight_kg=Decimal("12900"),
            ).model_dump(mode="json"),
            "comparisons": [{
                "field": "gross_weight_kg",
                "cmr_field": "gross_weight_kg",
                "invoice_field": "gross_weight_kg",
                "status": "mismatch",
                "cmr": cmr_evidence,
                "invoice": invoice_evidence,
                "difference": "500",
                "unit": "kg",
                "review_reason": None,
            }],
            "validation": {
                "status": "discrepancy_detected",
                "fields_with_discrepancies": ["gross_weight_kg"],
                "fields_requiring_review": [],
            },
        },
    )

    response = TestClient(main.app).post(
        "/shipments/compare",
        files={
            "cmr_file": ("cmr.pdf", b"%PDF-cmr", "application/pdf"),
            "invoice_file": (
                "invoice.pdf",
                b"%PDF-invoice",
                "application/pdf",
            ),
        },
    )

    assert response.status_code == 202
    job = response.json()
    assert job["status"] in {"queued", "processing", "completed"}

    client = TestClient(main.app)
    for _ in range(100):
        status_response = client.get(
            f"/shipments/compare/{job['job_id']}",
        )
        assert status_response.status_code == 200
        job = status_response.json()
        if job["status"] == "completed":
            break
        time.sleep(0.01)

    assert job["status"] == "completed"
    result = job["result"]
    assert result["validation"] == {
        "status": "discrepancy_detected",
        "fields_with_discrepancies": ["gross_weight_kg"],
        "fields_requiring_review": [],
    }
    assert result["comparisons"][0]["difference"] == "500"
    assert result["comparisons"][0]["cmr"]["page"] == 1
    assert result["comparisons"][0]["invoice"]["page"] == 1


def test_frontend_origin_is_allowed_for_api_preflight():
    response = TestClient(main.app).options(
        "/shipments/compare",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_production_access_code_is_required_and_protects_api(monkeypatch):
    access_code = "test-only-demo-code-with-more-than-32-characters"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_ACCESS_CODE", access_code)
    client = TestClient(main.app)

    assert client.get("/auth/check").status_code == 401
    assert client.get(
        "/auth/check",
        headers={"Authorization": "Bearer incorrect-code"},
    ).status_code == 401
    assert client.get(
        "/auth/check",
        headers={"Authorization": f"Bearer {access_code}"},
    ).json() == {"status": "authorized"}
    assert client.get("/shipments/compare/not-a-job").status_code == 401


def test_production_access_fails_closed_without_strong_code(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DEMO_ACCESS_CODE", raising=False)

    response = TestClient(main.app).get("/auth/check")

    assert response.status_code == 503


def test_comparison_job_exposes_failure_without_losing_status(monkeypatch):
    def fail_comparison(**_):
        raise ValueError("Invalid PDF file.")

    monkeypatch.setattr(
        shipment_job_service,
        "compare_shipment_pair",
        fail_comparison,
    )
    job_id = shipment_job_service.create_shipment_job()

    shipment_job_service.process_shipment_job(
        job_id,
        b"%PDF-cmr",
        "cmr.pdf",
        b"%PDF-invoice",
        "invoice.pdf",
    )

    job = shipment_job_service.get_shipment_job(job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error == "Invalid PDF file."


def test_synthetic_pdfs_complete_ocr_comparison_job_without_external_ai(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(tmp_path)

    def create_pdf(text):
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_textbox(
            fitz.Rect(72, 72, 540, 300),
            text,
            fontsize=12,
        )
        return pdf.tobytes()

    cmr_bytes = create_pdf(
        "CMR CONSIGNMENT NOTE\n"
        "Shipper: Example Freight GmbH\n"
        "Consignee: Example Receiver Ltd\n"
        "Gross weight: 12 400 kg\n"
        "Document reference: SYNTHETIC-CMR-001"
    )
    invoice_bytes = create_pdf(
        "COMMERCIAL INVOICE\n"
        "Seller: Example Freight GmbH\n"
        "Buyer: Example Receiver Ltd\n"
        "Shipper: Example Freight GmbH\n"
        "Ship to: Example Receiver Ltd\n"
        "Gross weight: 12 900 kg\n"
        "Invoice reference: SYNTHETIC-INV-001"
    )

    monkeypatch.setattr(
        shipment_comparison_service,
        "extract_cmr_fields",
        lambda **_: CMRSchema(
            sender_name="Example Freight GmbH",
            consignee_name="Example Receiver Ltd",
            gross_weight_kg=Decimal("12400"),
        ),
    )
    monkeypatch.setattr(
        shipment_comparison_service,
        "extract_invoice_fields",
        lambda _: InvoiceSchema(
            seller_name="Example Freight GmbH",
            buyer_name="Example Receiver Ltd",
            shipper_name="Example Freight GmbH",
            ship_to_name="Example Receiver Ltd",
            gross_weight_kg=Decimal("12900"),
        ),
    )
    monkeypatch.setattr(
        shipment_comparison_service,
        "explain_discrepancies",
        lambda comparisons: {
            comparison.field: DiscrepancyExplanation(
                field=comparison.field,
                summary="The CMR lists 12,400 kg and the invoice lists 12,900 kg.",
                recommended_action="Verify the gross weight against both originals.",
            )
            for comparison in comparisons
            if comparison.status == "mismatch"
        },
    )

    client = TestClient(main.app)
    response = client.post(
        "/shipments/compare",
        files={
            "cmr_file": ("synthetic-cmr.pdf", cmr_bytes, "application/pdf"),
            "invoice_file": (
                "synthetic-invoice.pdf",
                invoice_bytes,
                "application/pdf",
            ),
        },
    )

    assert response.status_code == 202
    job_id = response.json()["job_id"]
    for _ in range(100):
        status_response = client.get(f"/shipments/compare/{job_id}")
        assert status_response.status_code == 200
        job = status_response.json()
        if job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.01)

    assert job["status"] == "completed", job.get("error")
    result = job["result"]
    assert result["validation"]["status"] == "discrepancy_detected"
    assert result["validation"]["fields_with_discrepancies"] == [
        "gross_weight_kg",
    ]
    assert result["comparisons"][0]["status"] == "match"
    assert result["comparisons"][2]["difference"] == "500"
    assert result["comparisons"][2]["cmr"]["evidence"] == "Gross weight: 12 400 kg"
    assert result["comparisons"][2]["invoice"]["evidence"] == "Gross weight: 12 900 kg"
    assert "12,400 kg" in result["comparisons"][2]["explanation"]["summary"]
    assert not (tmp_path / "data" / "raw" / "uploads").exists()


def test_extraction_calls_run_concurrently(monkeypatch):
    extraction_barrier = Barrier(2, timeout=1)

    def fake_process_pdf(file_bytes, original_filename, **_):
        return _document(
            original_filename,
            original_filename,
            "Readable document text with enough content for extraction.",
        )

    def fake_cmr_extraction(**_):
        extraction_barrier.wait()
        return CMRSchema()

    def fake_invoice_extraction(ocr_text):
        extraction_barrier.wait()
        return InvoiceSchema()

    monkeypatch.setattr(
        shipment_comparison_service,
        "process_pdf",
        fake_process_pdf,
    )
    monkeypatch.setattr(
        shipment_comparison_service,
        "extract_cmr_fields",
        fake_cmr_extraction,
    )
    monkeypatch.setattr(
        shipment_comparison_service,
        "extract_invoice_fields",
        fake_invoice_extraction,
    )

    result = shipment_comparison_service.compare_shipment_pair(
        b"cmr",
        "cmr.pdf",
        b"invoice",
        "invoice.pdf",
    )

    assert result["documents"]["cmr"]["page_count"] == 1


def test_comparison_stage_timing_is_logged():
    logger = shipment_comparison_service.logger
    handler = logger.handlers[0]
    original_stream = handler.stream
    stream = StringIO()
    handler.setStream(stream)
    try:
        with shipment_comparison_service._timed_stage("test-job", "test-stage"):
            pass
    finally:
        handler.setStream(original_stream)

    assert (
        "shipment_comparison job_id=test-job stage=test-stage duration_ms="
        in stream.getvalue()
    )
