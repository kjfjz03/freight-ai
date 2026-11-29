
import pymupdf

pdf_path = "data/raw/uploads/31597d98-06d7-441a-a693-76d5c6b496a9.pdf"

pdf = pymupdf.open(pdf_path)
page = pdf[0]

# Render at high resolution
pix = page.get_pixmap(
    matrix=pymupdf.Matrix(3, 3),
    alpha=False
)

pix.save("data/raw/uploads/cmr_inspection.png")

pdf.close()

print("Image created: data/raw/uploads/cmr_inspection.png")
