
import fitz
from PIL import Image
import io

input_pdf = "data/raw/uploads/53fea238-eb09-4191-bbd5-8cded1b6f4a8.pdf"
output_pdf = "data/raw/uploads/scanned_test.pdf"

original = fitz.open(input_pdf)
scanned = fitz.open()

for page in original:
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)

    image_bytes = pix.tobytes("png")

    new_page = scanned.new_page(
        width=page.rect.width,
        height=page.rect.height
    )

    new_page.insert_image(
        new_page.rect,
        stream=image_bytes
    )

scanned.save(output_pdf)
scanned.close()
original.close()

print(f"Scanned PDF created: {output_pdf}")
