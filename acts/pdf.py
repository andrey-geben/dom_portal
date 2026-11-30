"""Печатная форма акта в PDF (reportlab, шрифт с кириллицей)."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT = "PortalArial"
FONT_BOLD = "PortalArial-Bold"
MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def _register_fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    fonts = Path(r"C:\Windows\Fonts")
    pdfmetrics.registerFont(TTFont(FONT, str(fonts / "arial.ttf")))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(fonts / "arialbd.ttf")))


def build_act_pdf(act) -> bytes:
    _register_fonts()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f"Акт № {act.number}",
    )

    base = ParagraphStyle("base", fontName=FONT, fontSize=9.5, leading=13)
    title = ParagraphStyle("title", fontName=FONT_BOLD, fontSize=13, leading=17, alignment=1)
    sub = ParagraphStyle("sub", fontName=FONT, fontSize=9, leading=12, alignment=1, textColor=colors.HexColor("#555555"))
    small = ParagraphStyle("small", fontName=FONT, fontSize=8, leading=11, textColor=colors.HexColor("#555555"))

    story = [
        Paragraph(f"Акт № {act.number} приёмки работ по содержанию и текущему ремонту общего имущества", title),
        Spacer(1, 4),
        Paragraph(
            f"{act.house} · {act.period.day} {MONTHS[act.period.month - 1]} {act.period.year} г.", sub
        ),
        Spacer(1, 10),
        Paragraph(
            f"<b>Исполнитель:</b> {act.contractor_name}"
            + (f", ИНН {act.contractor_inn}" if act.contractor_inn else ""),
            base,
        ),
        Paragraph(
            "<b>Представитель собственников:</b> "
            + (act.representative.full_name if act.representative else "—"),
            base,
        ),
        Spacer(1, 8),
    ]

    rows = [["№", "Вид работ", "Ед.", "Объём", "Цена, ₽", "Сумма, ₽"]]
    for item in act.items.all():
        rows.append([
            str(item.order),
            Paragraph(item.title, base),
            item.unit,
            f"{item.quantity:.2f}".rstrip("0").rstrip("."),
            f"{item.price:.2f}",
            f"{item.sum:.2f}",
        ])
    rows.append(["", "Итого", "", "", "", f"{act.total:.2f}"])

    table = Table(rows, colWidths=[10 * mm, 88 * mm, 14 * mm, 20 * mm, 20 * mm, 24 * mm])
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), FONT_BOLD),
    ]))
    story += [table, Spacer(1, 10)]

    story.append(
        Paragraph(
            "Работы выполнены в полном объёме и приняты"
            + (f". Замечания: {act.comment}" if act.comment else " без замечаний."),
            base,
        )
    )
    story += [Spacer(1, 12), Paragraph("Подписи сторон", ParagraphStyle(
        "h2", fontName=FONT_BOLD, fontSize=10.5, leading=14
    )), Spacer(1, 4)]

    signature_rows = [["Сторона", "Подпись", "Дата"]]
    for role, label in (
        ("contractor", "Управляющая организация"),
        ("resident", "Представитель собственников"),
    ):
        signature = act.signatures.filter(role=role).first()
        if signature:
            method = "ПЭП" if signature.method == "pep" else "УКЭП"
            mark = f"{method}, контрольная сумма {signature.document_hash[:12]}…"
            if signature.certificate:
                mark += f", сертификат {signature.certificate}"
            date_text = signature.signed_at.strftime("%d.%m.%Y %H:%M")
        else:
            mark, date_text = "—", ""
        signature_rows.append([label, Paragraph(mark, base), date_text])

    sign_table = Table(signature_rows, colWidths=[60 * mm, 90 * mm, 26 * mm])
    sign_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(sign_table)

    story += [Spacer(1, 12)]
    if act.document_hash:
        story.append(Paragraph(
            f"Контрольная сумма документа (SHA-256): {act.document_hash}", small
        ))
        story.append(Paragraph(
            "Подписано простой электронной подписью в соответствии с Федеральным законом № 63-ФЗ.",
            small,
        ))
    else:
        story.append(Paragraph("Документ не подписан.", small))

    doc.build(story)
    return buffer.getvalue()
