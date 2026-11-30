from collections import defaultdict

import cv2
import numpy as np
import pytesseract
from PIL import Image


def preprocess_image(image: Image.Image) -> Image.Image:
    """
    Improve image quality before OCR.
    """

    # Convert PIL image to OpenCV format
    image_cv = cv2.cvtColor(
        np.array(image),
        cv2.COLOR_RGB2BGR
    )

    # Convert to grayscale
    gray = cv2.cvtColor(
        image_cv,
        cv2.COLOR_BGR2GRAY
    )

    # Reduce noise
    denoised = cv2.GaussianBlur(
        gray,
        (3, 3),
        0
    )

    # Apply adaptive threshold
    processed = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11
    )

    return Image.fromarray(processed)


def extract_text_from_image(image: Image.Image) -> dict:
    """
    Extract text from an image using Tesseract.
    """

    processed_image = preprocess_image(image)

    ocr_data = pytesseract.image_to_data(
        processed_image,
        lang="eng",
        config="--psm 6",
        output_type=pytesseract.Output.DICT
    )

    lines = defaultdict(list)
    for index, word in enumerate(ocr_data["text"]):
        word = word.strip()
        if word:
            line_id = (
                ocr_data["page_num"][index],
                ocr_data["block_num"][index],
                ocr_data["par_num"][index],
                ocr_data["line_num"][index],
            )
            lines[line_id].append(word)

    text = "\n".join(" ".join(words) for words in lines.values())
    confidences = [
        float(conf)
        for conf in ocr_data["conf"]
        if conf != "-1" and float(conf) >= 0
    ]

    average_confidence = (
        sum(confidences) / len(confidences)
        if confidences
        else 0.0
    )

    return {
        "text": text,
        "average_confidence": round(average_confidence, 2)
    }