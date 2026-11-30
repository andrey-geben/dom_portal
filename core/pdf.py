"""Общие средства PDF: шрифты с кириллицей и базовые стили."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONT = "PortalArial"
FONT_BOLD = "PortalArial-Bold"


def _find_font(names: list[str]) -> Path | None:
    for candidate in names:
        path = Path(candidate)
        if path.exists():
            return path
    return None


def register_fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    regular = _find_font([
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
    ])
    bold = _find_font([
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    ]) or regular
    if regular is None:
        raise RuntimeError("Не найден шрифт с кириллицей для PDF")
    pdfmetrics.registerFont(TTFont(FONT, str(regular)))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold)))


def styles() -> dict:
    register_fonts()
    return {
        "base": ParagraphStyle("base", fontName=FONT, fontSize=9.5, leading=13),
        "title": ParagraphStyle("title", fontName=FONT_BOLD, fontSize=13, leading=17, alignment=1),
        "sub": ParagraphStyle(
            "sub", fontName=FONT, fontSize=9, leading=12, alignment=1,
            textColor=colors.HexColor("#555555"),
        ),
        "small": ParagraphStyle(
            "small", fontName=FONT, fontSize=8, leading=11,
            textColor=colors.HexColor("#555555"),
        ),
        "h2": ParagraphStyle("h2", fontName=FONT_BOLD, fontSize=10.5, leading=14),
    }
