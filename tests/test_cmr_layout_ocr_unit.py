from unittest.mock import patch

from PIL import Image

from ai.ocr.cmr_layout_ocr import (
    _extract_weight_candidate,
    _read_variant,
    extract_cmr_box,
)


def test_extract_weight_candidate_normalizes_separators():
    assert _extract_weight_candidate("Gross weight\n24 500 kg") == "24500"
    assert _extract_weight_candidate("24.500 kg") == "24500"


def test_extract_weight_candidate_handles_common_ocr_substitutions():
    assert _extract_weight_candidate("24 50D kg") == "24500"
    assert _extract_weight_candidate("24 S00 bg") == "24500"


def test_extract_weight_candidate_rejects_text_without_weight():
    assert _extract_weight_candidate("Gross weight unreadable") is None


def test_read_variant_uses_one_tesseract_pass_for_text_and_confidence():
    ocr_data = {
        "text": ["Gross", "weight", "24", "500", "kg"],
        "page_num": [1, 1, 1, 1, 1],
        "block_num": [1, 1, 1, 1, 1],
        "par_num": [1, 1, 1, 1, 1],
        "line_num": [1, 1, 2, 2, 2],
        "conf": ["90", "80", "70", "80", "90"],
    }

    with (
        patch(
            "ai.ocr.cmr_layout_ocr.pytesseract.image_to_data",
            return_value=ocr_data,
        ) as image_to_data,
        patch(
            "ai.ocr.cmr_layout_ocr.pytesseract.image_to_string",
        ) as image_to_string,
    ):
        result = _read_variant(Image.new("L", (1, 1)))

    assert result == {
        "text": "Gross weight\n24 500 kg",
        "confidence": 82.0,
    }
    image_to_data.assert_called_once()
    image_to_string.assert_not_called()


def test_extract_cmr_box_rejects_invalid_relative_box():
    image = Image.new("RGB", (100, 100), "white")

    try:
        extract_cmr_box(image, (0.8, 0.1, 0.2, 0.9))
    except ValueError:
        return

    raise AssertionError("invalid relative box was accepted")
