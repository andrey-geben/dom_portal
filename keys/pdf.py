"""Печатная форма журнала ключей."""
from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.pdf import FONT, FONT_BOLD, styles

MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def build_journal_pdf(issues, house, year: int, month: int) -> bytes:
    style = styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=10 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title=f"Журнал ключей {month:02d}.{year}",
    )

    story = [
        Paragraph("Журнал учёта выдачи и возврата ключей от общего имущества", style["title"]),
        Paragraph(f"{house} · {MONTHS[month - 1]} {year} г. · записей: {len(issues)}", style["sub"]),
        Spacer(1, 8),
    ]

    rows = [[
        "№", "Ключ", "Назначение", "Кому выдан", "Организация", "Цель",
        "Выдан", "Плановый возврат", "Возвращён", "Кто выдал",
    ]]
    for issue in issues:
        rows.append([
            str(issue.pk),
            issue.key.code,
            Paragraph(issue.key.title, style["base"]),
            Paragraph(issue.issued_to, style["base"]),
            issue.organization or "",
            Paragraph(issue.purpose, style["base"]),
            issue.issued_at.strftime("%d.%m.%Y %H:%M"),
            issue.planned_return_at.strftime("%d.%m.%Y %H:%M") if issue.planned_return_at else "",
            issue.returned_at.strftime("%d.%m.%Y %H:%M") if issue.returned_at else "не возвращён",
            issue.issued_by.get_username() if issue.issued_by else "",
        ])

    table = Table(
        rows,
        colWidths=[10 * mm, 18 * mm, 42 * mm, 42 * mm, 32 * mm, 40 * mm, 26 * mm, 26 * mm, 26 * mm, 22 * mm],
        repeatRows=1,
    )
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [table, Spacer(1, 10)]

    story.append(Paragraph(
        "Ключи от помещений общего имущества хранятся в специально отведённом запираемом месте, "
        "выдаются под запись в журнале с указанием цели и срока возврата. Инвентаризация реестра "
        "проводится не реже одного раза в год и при смене ответственного лица. "
        "Журнал ведётся в электронной форме, при проверке выгружается с подписью ответственного.",
        style["small"],
    ))
    story += [Spacer(1, 16)]
    story.append(Paragraph("Ответственный за хранение ключей: ______________________ / ____________________", style["base"]))
    story.append(Paragraph("Дата: «____» ______________ 20___ г.", style["base"]))

    doc.build(story)
    return buffer.getvalue()
