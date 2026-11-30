from io import BytesIO
import json
from pathlib import Path

import fitz
import numpy as np
from PIL import Image, ImageFilter


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATASET_DIR = PROJECT_ROOT / "data" / "evaluation" / "synthetic"
DOCUMENT_DIR = DATASET_DIR / "documents"

_CASES = (
    {
        "record_id": "synthetic-match",
        "cmr": {
            "cmr_number": "SYN-CMR-001",
            "sender_name": "Northstar Freight GmbH",
            "consignee_name": "Harbor Retail Ltd",
            "gross_weight_kg": "12400",
        },
        "invoice": {
            "invoice_number": "SYN-INV-001",
            "seller_name": "Northstar Freight GmbH",
            "buyer_name": "Harbor Retail Ltd",
            "shipper_name": "Northstar Freight GmbH",
            "ship_to_name": "Harbor Retail Ltd",
            "gross_weight_kg": "12400",
        },
        "discrepancies": [],
    },
    {
        "record_id": "synthetic-weight-mismatch",
        "cmr": {
            "cmr_number": "SYN-CMR-002",
            "sender_name": "Meadowline Transport GmbH",
            "consignee_name": "Central Parts BV",
            "gross_weight_kg": "12400",
        },
        "invoice": {
            "invoice_number": "SYN-INV-002",
            "seller_name": "Meadowline Transport GmbH",
            "buyer_name": "Central Parts BV",
            "shipper_name": "Meadowline Transport GmbH",
            "ship_to_name": "Central Parts BV",
            "gross_weight_kg": "12900",
        },
        "discrepancies": ["gross_weight_kg"],
    },
    {
        "record_id": "synthetic-receiver-mismatch",
        "cmr": {
            "cmr_number": "SYN-CMR-003",
            "sender_name": "Blueway Cargo Ltd",
            "consignee_name": "Westport Stores Ltd",
            "gross_weight_kg": "8700",
        },
        "invoice": {
            "invoice_number": "SYN-INV-003",
            "seller_name": "Blueway Cargo Ltd",
            "buyer_name": "Westport Stores Ltd",
            "shipper_name": "Blueway Cargo Ltd",
            "ship_to_name": "Westport Distribution Ltd",
            "gross_weight_kg": "8700",
        },
        "discrepancies": ["receiver"],
    },
    {
        "record_id": "synthetic-scan-match",
        "scanned": True,
        "cmr": {
            "cmr_number": "SYN-CMR-004",
            "sender_name": "Riverside Logistics GmbH",
            "consignee_name": "Summit Wholesale BV",
            "gross_weight_kg": "18600",
        },
        "invoice": {
            "invoice_number": "SYN-INV-004",
            "seller_name": "Riverside Logistics GmbH",
            "buyer_name": "Summit Wholesale BV",
            "shipper_name": "Riverside Logistics GmbH",
            "ship_to_name": "Summit Wholesale BV",
            "gross_weight_kg": "18600",
        },
        "discrepancies": [],
    },
    {
        "record_id": "synthetic-scan-weight-mismatch",
        "scanned": True,
        "cmr": {
            "cmr_number": "SYN-CMR-005",
            "sender_name": "Pinecrest Carriers Ltd",
            "consignee_name": "Eastfield Market GmbH",
            "gross_weight_kg": "9800",
        },
        "invoice": {
            "invoice_number": "SYN-INV-005",
            "seller_name": "Pinecrest Carriers Ltd",
            "buyer_name": "Eastfield Market GmbH",
            "shipper_name": "Pinecrest Carriers Ltd",
            "ship_to_name": "Eastfield Market GmbH",
            "gross_weight_kg": "10300",
        },
        "discrepancies": ["gross_weight_kg"],
    },
    {
        "record_id": "synthetic-scan-receiver-mismatch",
        "scanned": True,
        "cmr": {
            "cmr_number": "SYN-CMR-006",
            "sender_name": "Silverpath Transport BV",
            "consignee_name": "Oakline Components Ltd",
            "gross_weight_kg": "7600",
        },
        "invoice": {
            "invoice_number": "SYN-INV-006",
            "seller_name": "Silverpath Transport BV",
            "buyer_name": "Oakline Components Ltd",
            "shipper_name": "Silverpath Transport BV",
            "ship_to_name": "Oakline Industrial Ltd",
            "gross_weight_kg": "7600",
        },
        "discrepancies": ["receiver"],
    },
)


def _write_pdf(
    path: Path,
    heading: str,
    fields: dict[str, str],
    *,
    scanned: bool = False,
    noise_seed: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    try:
        page = document.new_page()
        body = "\n".join([heading, "", *(
            f"{label}: {value}" for label, value in fields.items()
        )])
        page.insert_textbox(
            fitz.Rect(72, 72, 540, 700),
            body,
            fontsize=12,
            lineheight=1.5,
        )
        if not scanned:
            document.save(path)
            return

        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        image = Image.frombytes(
            "RGB",
            (pixmap.width, pixmap.height),
            pixmap.samples,
        ).convert("L")
        image = image.rotate(
            0.25 if noise_seed % 2 else -0.25,
            fillcolor=255,
        )
        pixels = np.asarray(image, dtype=np.int16)
        noise = np.random.default_rng(noise_seed).normal(
            loc=0,
            scale=2.5,
            size=pixels.shape,
        )
        image = Image.fromarray(
            np.clip(pixels + noise, 0, 255).astype(np.uint8),
        ).filter(ImageFilter.GaussianBlur(radius=0.2))

        image_stream = BytesIO()
        image.save(image_stream, format="JPEG", quality=88)
        scanned_document = fitz.open()
        try:
            scanned_page = scanned_document.new_page(
                width=page.rect.width,
                height=page.rect.height,
            )
            scanned_page.insert_image(
                scanned_page.rect,
                stream=image_stream.getvalue(),
            )
            scanned_document.save(path)
        finally:
            scanned_document.close()
    finally:
        document.close()


def generate_dataset() -> Path:
    DOCUMENT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []

    for case in _CASES:
        record_id = case["record_id"]
        cmr = case["cmr"]
        invoice = case["invoice"]
        cmr_path = DOCUMENT_DIR / f"{record_id}-cmr.pdf"
        invoice_path = DOCUMENT_DIR / f"{record_id}-invoice.pdf"

        _write_pdf(
            cmr_path,
            "CMR INTERNATIONAL CONSIGNMENT NOTE",
            {
                "CMR number": cmr["cmr_number"],
                "Sender": cmr["sender_name"],
                "Consignee": cmr["consignee_name"],
                "Gross weight": f'{cmr["gross_weight_kg"]} kg',
            },
            scanned=case.get("scanned", False),
            noise_seed=len(rows) * 2,
        )
        _write_pdf(
            invoice_path,
            "COMMERCIAL INVOICE",
            {
                "Invoice number": invoice["invoice_number"],
                "Seller": invoice["seller_name"],
                "Buyer": invoice["buyer_name"],
                "Shipper": invoice["shipper_name"],
                "Ship to": invoice["ship_to_name"],
                "Gross weight": f'{invoice["gross_weight_kg"]} kg',
            },
            scanned=case.get("scanned", False),
            noise_seed=len(rows) * 2 + 1,
        )

        rows.append({
            "record_id": record_id,
            "cmr_pdf": f"documents/{cmr_path.name}",
            "invoice_pdf": f"documents/{invoice_path.name}",
            "expected": {
                "cmr": cmr,
                "invoice": invoice,
                "discrepancies": case["discrepancies"],
            },
        })

    dataset_path = DATASET_DIR / "synthetic_labels.jsonl"
    dataset_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    return dataset_path


if __name__ == "__main__":
    print(generate_dataset())
