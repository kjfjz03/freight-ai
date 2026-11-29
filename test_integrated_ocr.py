
from pathlib import Path
from ai.ocr.pdf_ocr_service import extract_pdf_pages

pdf_path = Path(
    "data/raw/uploads/31597d98-06d7-441a-a693-76d5c6b496a9.pdf"

)

pages = extract_pdf_pages(pdf_path.read_bytes())

for page in pages:
    print("\nPAGE:", page["page"])
    print("METHOD:", page["method"])

    print("\nFULL PAGE OCR:")
    print(page["text"])

    print("\nSPECIALIZED CMR FIELDS:")
    print(page["cmr_fields"])
