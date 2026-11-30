"""Серверное распознавание показаний (tesseract)."""
from __future__ import annotations

import io
import os
import re

from PIL import Image, ImageOps

try:  # необязательная зависимость
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None

TESSERACT_CMD = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

if pytesseract is not None and os.path.exists(TESSERACT_CMD):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD


class OcrUnavailable(Exception):
    """Серверное распознавание не настроено."""


def is_available() -> bool:
    return pytesseract is not None and os.path.exists(TESSERACT_CMD)


def recognize(data: bytes) -> dict:
    """Распознать цифры на снимке табло."""
    if not is_available():
        raise OcrUnavailable("Серверное распознавание не настроено.")

    image = Image.open(io.BytesIO(data)).convert("L")
    if image.width < 200:
        image = image.resize((image.width * 3, image.height * 3), Image.LANCZOS)
    else:
        image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
    image = ImageOps.autocontrast(image)

    runs: list[str] = []
    for psm in ("7", "8", "6"):
        text = pytesseract.image_to_string(
            image, config=f"--psm {psm} -c tessedit_char_whitelist=0123456789"
        )
        runs = re.findall(r"\d{3,9}", text)
        if runs:
            break

    unique: list[str] = []
    for value in sorted(set(runs), key=lambda item: (abs(len(item) - 5), -len(item))):
        unique.append(value)

    return {
        "digits": unique[0] if unique else "",
        "candidates": unique[:5],
        "engine": "tesseract",
    }
