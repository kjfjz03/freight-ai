
import fitz

from PIL import Image

from ai.ocr.ocr_service import extract_text_from_image
from ai.ocr.cmr_layout_ocr import extract_gross_weight


def extract_pdf_pages(
    pdf_bytes: bytes,
    include_cmr_fields: bool = True,
) -> list[dict]:
    """
    Extract text from digital pages and use OCR
    for scanned pages.

    For scanned CMR pages, optionally perform specialized
    OCR on box 11 (gross weight).
    """

    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    results = []

    try:
        for page_number, page in enumerate(pdf, start=1):

            digital_text = page.get_text("text").strip()

            if len(digital_text) >= 40:

                results.append({
                    "page": page_number,
                    "text": digital_text,
                    "method": "digital_extraction",
                    "confidence": None,
                    "cmr_fields": {}
                })

            else:
                # Render at 3x resolution.
                pix = page.get_pixmap(
                    matrix=fitz.Matrix(3, 3),
                    alpha=False
                )

                image = Image.frombytes(
                    "RGB",
                    [pix.width, pix.height],
                    pix.samples
                )

                # General full-page OCR.
                ocr_result = extract_text_from_image(image)

                cmr_fields = {}
                if include_cmr_fields:
                    cmr_fields["gross_weight"] = extract_gross_weight(image)

                results.append({
                    "page": page_number,
                    "text": ocr_result["text"],
                    "method": "ocr",
                    "confidence": ocr_result["average_confidence"],
                    "cmr_fields": cmr_fields
                })

    finally:
        pdf.close()

    return results
