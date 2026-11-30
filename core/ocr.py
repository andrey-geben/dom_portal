"""Серверное распознавание показаний (tesseract) с подготовкой под ЖК-дисплеи."""
from __future__ import annotations

import io
import os
import re

from PIL import Image, ImageChops, ImageFilter, ImageOps

try:  # необязательная зависимость
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None

TESSERACT_CMD = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

if pytesseract is not None and os.path.exists(TESSERACT_CMD):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

PSM_MODES = ("7", "8", "6", "13")


class OcrUnavailable(Exception):
    """Серверное распознавание не настроено."""


def is_available() -> bool:
    return pytesseract is not None and os.path.exists(TESSERACT_CMD)


def _upscale(image: Image.Image, factor: int) -> Image.Image:
    return image.resize((image.width * factor, image.height * factor), Image.LANCZOS)


def _lcd_enhance(image: Image.Image) -> Image.Image:
    """Убрать фон и подсветку: вычитание локального размытия + порог."""
    background = image.filter(ImageFilter.BoxBlur(12))
    diff = ImageChops.difference(image, background)
    diff = ImageOps.autocontrast(diff, cutoff=2)
    diff = diff.filter(ImageFilter.MedianFilter(3))
    return diff


def prepare(data: bytes, mode: str = "auto") -> tuple[Image.Image, str]:
    """Подготовить изображение к распознаванию. Возвращает картинку и пометку режима."""
    image = Image.open(io.BytesIO(data)).convert("L")
    factor = 3 if image.width < 800 else 2
    image = _upscale(image, factor)

    used = mode
    if mode == "lcd":
        image = _lcd_enhance(image)
        image = ImageOps.invert(image) if image.getpixel((0, 0)) < 128 else image
        used = "lcd"
    else:
        mean = sum(image.resize((1, 1)).getdata()) / 1
        if mean < 110:  # тёмный кадр или светлые цифры на тёмном
            image = ImageOps.autocontrast(image, cutoff=1)
            image = ImageOps.invert(image)
            used = "lcd-auto"
        image = image.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=3))
        image = ImageOps.autocontrast(image, cutoff=1)

    return image, used


def recognize(data: bytes, mode: str = "auto") -> dict:
    """Распознать цифры на снимке табло."""
    if not is_available():
        raise OcrUnavailable("Серверное распознавание не настроено.")

    image, used = prepare(data, mode)

    best_text = ""
    best_runs: list[str] = []
    for psm in PSM_MODES:
        text = pytesseract.image_to_string(
            image, config=f"--psm {psm} -c tessedit_char_whitelist=0123456789"
        )
        runs = re.findall(r"\d{3,9}", text)
        if runs and (not best_runs or len(runs[0]) > len(best_runs[0])):
            best_text = text
            best_runs = runs

    unique: list[str] = []
    for value in sorted(set(best_runs), key=lambda item: (abs(len(item) - 5), -len(item))):
        unique.append(value)

    return {
        "digits": unique[0] if unique else "",
        "candidates": unique[:5],
        "engine": "tesseract",
        "mode": used,
        "raw": best_text.strip()[:80],
    }


def recognize_many(frames: list[bytes], mode: str = "auto") -> dict:
    """Распознать серию кадров и выбрать значение по большинству."""
    from collections import Counter

    votes: Counter[str] = Counter()
    modes: Counter[str] = Counter()
    errors = 0

    for frame in frames[:10]:
        try:
            result = recognize(frame, mode)
        except OcrUnavailable:
            raise
        except Exception:
            errors += 1
            continue
        modes[result.get("mode", mode)] += 1
        if result["digits"]:
            votes[result["digits"]] += 1

    if not votes:
        return {
            "digits": "",
            "candidates": [],
            "votes": 0,
            "frames": len(frames),
            "errors": errors,
            "engine": "tesseract",
            "mode": modes.most_common(1)[0][0] if modes else mode,
        }

    best, best_votes = votes.most_common(1)[0]
    return {
        "digits": best,
        "candidates": [value for value, _ in votes.most_common(5)],
        "votes": best_votes,
        "frames": len(frames),
        "errors": errors,
        "engine": "tesseract",
        "mode": modes.most_common(1)[0][0] if modes else mode,
    }
