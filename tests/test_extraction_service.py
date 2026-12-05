from backend.app.schemas.invoice import InvoiceSchema
from backend.app.services import extraction_service


def test_invoice_extraction_identifies_sender_labels_as_seller(monkeypatch):
    captured = {}

    def fake_extract(prompt, schema):
        captured["prompt"] = prompt
        assert schema is InvoiceSchema
        return InvoiceSchema(seller_name="ACME GmbH")

    monkeypatch.setattr(extraction_service, "_extract_with_schema", fake_extract)

    invoice = extraction_service.extract_invoice_fields(
        "Sender: ACME GmbH\nInvoice total: EUR 100"
    )

    assert invoice.seller_name == "ACME GmbH"
    assert "sender/consignor" in captured["prompt"]
    assert "seller_name is the invoice-side counterpart of" in captured["prompt"]
