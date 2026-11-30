
import re
from collections import defaultdict

import cv2
import numpy as np
import pytesseract

from PIL import Image, ImageOps, ImageEnhance


# Relative coordinates for box 11 in the current CMR template.
CMR_BOX_11 = (0.7007, 0.4183, 0.8739, 0.5370)


def _prepare_variants(crop: Image.Image) -> dict[str, Image.Image]:
    """Generate alternative OCR preprocessing versions."""

    gray = ImageOps.grayscale(crop)
    gray = ImageEnhance.Contrast(gray).enhance(2)

    # Variant 1: Current approach, with 3x upscaling.
    contrast = gray.resize(
        (gray.width * 3, gray.height * 3),
        Image.Resampling.LANCZOS,
    )

    # Upscale before applying thresholding.
    enlarged = gray.resize(
        (gray.width * 2, gray.height * 2),
        Image.Resampling.LANCZOS,
    )

    image_array = np.array(enlarged)

    # Variant 2: Otsu thresholding.
    _, otsu_array = cv2.threshold(
        image_array,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )

    # Variant 3: Adaptive thresholding.
    min_dimension = min(enlarged.size)
    if min_dimension >= 3:
        block_size = min(31, min_dimension)
        if block_size % 2 == 0:
            block_size -= 1
        block_size = max(3, block_size)

        adaptive_array = cv2.adaptiveThreshold(
            image_array,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            block_size,
            11,
        )
    else:
        adaptive_array = image_array

    return {
        "contrast_3x": contrast,
        "otsu_2x": Image.fromarray(otsu_array),
        "adaptive_2x": Image.fromarray(adaptive_array),
    }


def _read_variant(image: Image.Image) -> dict:
    """Run Tesseract and collect text and confidence."""

    config = "--psm 6"

    data = pytesseract.image_to_data(
        image,
        lang="eng",
        config=config,
        output_type=pytesseract.Output.DICT,
    )

    lines = defaultdict(list)
    for index, word in enumerate(data.get("text", [])):
        word = word.strip()
        if word:
            line_id = (
                data["page_num"][index],
                data["block_num"][index],
                data["par_num"][index],
                data["line_num"][index],
            )
            lines[line_id].append(word)

    confidences = []
    for value in data.get("conf", []):
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            continue
        if confidence >= 0:
            confidences.append(confidence)

    confidence = (
        sum(confidences) / len(confidences)
        if confidences
        else 0.0
    )
    text = "\n".join(" ".join(words) for words in lines.values())

    return {
        "text": text,
        "confidence": round(confidence, 2),
    }


def _extract_weight_candidate(text: str) -> str | None:
    """Extract and normalize a gross-weight value before a kg unit."""

    if not text:
        return None

    unit_pattern = re.compile(
        r"(?<![A-Za-z])(?:k[gq]|[b]g)\b",
        re.IGNORECASE,
    )
    number_pattern = re.compile(
        r"[0-9OoQqSsDdBbIiLlZzGg][0-9OoQqSsDdBbIiLlZzGg \t.,]{0,20}$",
    )
    substitutions = str.maketrans({
        "o": "0", "O": "0", "q": "0", "Q": "0",
        "s": "5", "S": "5", "d": "0", "D": "0",
        "b": "8", "B": "8", "i": "1", "I": "1",
        "l": "1", "L": "1", "z": "2", "Z": "2",
        "g": "6", "G": "6",
    })

    for unit_match in unit_pattern.finditer(text):
        prefix = text[max(0, unit_match.start() - 25):unit_match.start()]
        number_match = number_pattern.search(prefix)
        if not number_match:
            continue

        normalized = number_match.group(0).translate(substitutions)
        digits = re.sub(r"\D", "", normalized)
        if digits:
            return digits

    return None


def extract_cmr_box(
    image: Image.Image,
    relative_box: tuple[float, float, float, float],
) -> dict:
    """Extract text from a specific CMR region."""

    if not isinstance(relative_box, tuple) or len(relative_box) != 4:
        raise ValueError("relative_box must contain left, top, right, and bottom")

    left, top, right, bottom = relative_box
    if not all(isinstance(value, (int, float)) for value in relative_box):
        raise TypeError("relative_box coordinates must be numbers")
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("relative_box coordinates must be ordered and within [0, 1]")

    width, height = image.size

    crop = image.crop((
        int(left * width),
        int(top * height),
        int(right * width),
        int(bottom * height),
    ))

    if crop.width < 1 or crop.height < 1:
        raise ValueError("relative_box produced an empty crop")

    variants = _prepare_variants(crop)

    results = {
        name: _read_variant(variant)
        for name, variant in variants.items()
    }

    # Group variants by the gross-weight candidate they detected.
    candidates = {}

    for name, result in results.items():
        weight = _extract_weight_candidate(result["text"])

        if weight is not None:
            candidates.setdefault(weight, []).append(name)

    if candidates:
        # Prefer agreement between preprocessing variants.
        # Confidence is only used to break ties.
        selected_weight = max(
            candidates,
            key=lambda weight: (
                len(candidates[weight]),
                max(
                    results[name]["confidence"]
                    for name in candidates[weight]
                ),
            ),
        )

        selected_variant = max(
            candidates[selected_weight],
            key=lambda name: results[name]["confidence"],
        )

        selection_reason = "weight_consensus"

    else:
        # No readable weight candidate: retain the best
        # confidence result, but do not invent a value.
        selected_variant = max(
            results,
            key=lambda name: results[name]["confidence"],
        )

        selection_reason = "highest_ocr_confidence_no_weight_detected"

    selected = results[selected_variant]

    return {
        "text": selected["text"],
        "confidence": selected["confidence"],
        "preprocessing": selected_variant,
        "selection_reason": selection_reason,
        "detected_weight_kg": _extract_weight_candidate(
            selected["text"]
        ),
        "variant_results": results,
    }


def extract_gross_weight(image: Image.Image) -> dict:
    """Extract gross weight from CMR box 11."""

    result = extract_cmr_box(image, CMR_BOX_11)

    return {
        "field": "gross_weight_kg",
        "box": 11,
        **result,
    }
