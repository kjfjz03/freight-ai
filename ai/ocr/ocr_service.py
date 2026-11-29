import pytesseract
import cv2

from PIL import Image
from io import BytesIO
import numpy as np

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

    # Extract text
    text = pytesseract.image_to_string(
        processed_image,
        lang="eng",
        config="--psm 6"
    )

    # Extract OCR data including confidence scores
    ocr_data = pytesseract.image_to_data(
        processed_image,
        lang="eng",
        config="--psm 6",
        output_type=pytesseract.Output.DICT
    )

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
        "text": text.strip(),
        "average_confidence": round(average_confidence, 2)
    }