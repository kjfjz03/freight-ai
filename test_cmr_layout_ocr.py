
from pathlib import Path
from PIL import Image

from ai.ocr.cmr_layout_ocr import extract_gross_weight


image_path = Path("data/raw/uploads/cmr_inspection.png")

image = Image.open(image_path).convert("RGB")

result = extract_gross_weight(image)

print("\nCMR FIELD EXTRACTION")
print("--------------------")
print(result)
