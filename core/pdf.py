"""Общие средства PDF: шрифты с кириллицей и базовые стили."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONT = "PortalArial"
FONT_BOLD = "PortalArial-Bold"


def register_fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    fonts = Path(r"C:\Windows\Fonts")
    regular = fonts / "arial.ttf"
    bold = fonts / "arialbd.ttf"
    if not regular.exists():
        # запасной вариант — DejaVu, если есть в системе
        alt = fonts / "DejaVuSans.ttf"
        regular = alt if alt.exists() else regular
        bold = fonts / "DejaVuSans-Bold.ttf" if (fonts / "DejaVuSans-Bold.ttf").exists() else regular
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
