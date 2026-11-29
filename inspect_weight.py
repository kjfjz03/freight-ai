
from pathlib import Path
from PIL import Image, ImageOps, ImageEnhance
import pytesseract


def crop_cmr_field(
    image: Image.Image,
    relative_box: tuple[float, float, float, float]
) -> Image.Image:
    """Crop a CMR field using relative image coordinates."""

    width, height = image.size

    left, top, right, bottom = relative_box

    box = (
        int(left * width),
        int(top * height),
        int(right * width),
        int(bottom * height)
    )

    return image.crop(box)


image = Image.open(
    "data/raw/uploads/cmr_inspection.png"
).convert("RGB")

# Box 11: Gross weight (template-specific coordinates).
box_11 = crop_cmr_field(
    image,
    (0.7007, 0.4183, 0.8739, 0.5370)
)

# Image preprocessing.
gray = ImageOps.grayscale(box_11)
gray = ImageEnhance.Contrast(gray).enhance(2)
gray = gray.resize(
    (gray.width * 3, gray.height * 3)
)

gray.save("data/raw/uploads/weight_crop.png")

# OCR.
text = pytesseract.image_to_string(
    gray,
    lang="eng",
    config="--psm 6"
)

print("CMR BOX 11 — GROSS WEIGHT")
print("-------------------------")
print(text)
