
from pathlib import Path

from ai.ocr.pdf_ocr_service import extract_pdf_pages
from backend.app.services.extraction_service import extract_cmr_fields


pdf_path = Path(
    "data/raw/uploads/31597d98-06d7-441a-a693-76d5c6b496a9.pdf"

)

pages = extract_pdf_pages(pdf_path.read_bytes())

# Combine full-page OCR.
full_text = "\n\n".join(
    f"PAGE {page['page']}\n{page['text']}"
    for page in pages
)

# Collect specialized field evidence.
specialized_fields = []

for page in pages:
    for field in page.get("cmr_fields", {}).values():
        specialized_fields.append({
            "page": page["page"],
            **field,
        })

result = extract_cmr_fields(
    ocr_text=full_text,
    specialized_fields=specialized_fields,
)

print("\nEXTRACTED CMR DATA")
print("------------------")
print(result.model_dump_json(indent=2))

print("\nGROSS WEIGHT:")
print(result.gross_weight_kg)
