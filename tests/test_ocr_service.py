from unittest.mock import patch

from PIL import Image

from ai.ocr import ocr_service


def test_extract_text_uses_one_tesseract_pass_for_text_and_confidence():
    ocr_data = {
        "text": ["Freight", "invoice", "", "number", "123"],
        "page_num": [1, 1, 1, 1, 1],
        "block_num": [1, 1, 1, 1, 1],
        "par_num": [1, 1, 1, 1, 1],
        "line_num": [1, 1, 1, 2, 2],
        "conf": ["90", "80", "-1", "70", "90"],
    }

    with (
        patch.object(
            ocr_service,
            "preprocess_image",
            return_value=Image.new("L", (1, 1)),
        ),
        patch.object(
            ocr_service.pytesseract,
            "image_to_data",
            return_value=ocr_data,
        ) as image_to_data,
        patch.object(ocr_service.pytesseract, "image_to_string") as image_to_string,
    ):
        result = ocr_service.extract_text_from_image(Image.new("RGB", (1, 1)))

    assert result == {
        "text": "Freight invoice\nnumber 123",
        "average_confidence": 82.5,
    }
    image_to_data.assert_called_once()
    image_to_string.assert_not_called()
