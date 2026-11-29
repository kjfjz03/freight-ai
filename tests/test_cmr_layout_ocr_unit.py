from PIL import Image

from ai.ocr.cmr_layout_ocr import (
    _extract_weight_candidate,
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


def test_extract_cmr_box_rejects_invalid_relative_box():
    image = Image.new("RGB", (100, 100), "white")

    try:
        extract_cmr_box(image, (0.8, 0.1, 0.2, 0.9))
    except ValueError:
        return

    raise AssertionError("invalid relative box was accepted")
