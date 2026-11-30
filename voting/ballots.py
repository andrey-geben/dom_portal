"""Бумажные бюллетени ОСС: для голосования с подписью."""
from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.pdf import FONT, FONT_BOLD, styles

CHECKBOX = "☐"


def _header(owner, meeting, style) -> list:
    premises = ", ".join(owner["premises"])
    return [
        Paragraph("БЮЛЛЕТЕНЬ для голосования на общем собрании собственников", style["title"]),
        Paragraph(f"{meeting.house} · {meeting.title}", style["sub"]),
        Spacer(1, 6),
        Paragraph(
            f"Собственник: <b>{owner['person'].full_name}</b><br/>"
            f"Помещение: {premises} · площадь: {owner['area']:.1f} м²",
            style["base"],
        ),
        Spacer(1, 4),
    ]


def build_ballots_pdf(meeting, owners: list[dict]) -> bytes:
    style = styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=12 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm,
        title=f"Бюллетени ОСС {meeting.pk}",
    )
    story: list = []

    for index, owner in enumerate(owners):
        story += _header(owner, meeting, style)

        rows = [["№", "Вопрос повестки", "За", "Против", "Воздержался"]]
        for item in meeting.items.all():
            rows.append([
                str(item.order),
                Paragraph(item.title, style["base"]),
                CHECKBOX,
                CHECKBOX,
                CHECKBOX,
            ])

        table = Table(rows, colWidths=[9 * mm, 92 * mm, 16 * mm, 20 * mm, 26 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), FONT),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
            ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
            ("ALIGN", (2, 1), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story += [table, Spacer(1, 12)]

        story += [
            Paragraph(
                "Подпись собственника: ____________________________ "
                "Дата: «____» ______________ 20___ г.",
                style["base"],
            ),
            Spacer(1, 8),
            Paragraph(
                "Бюллетень заполняется собственноручно. Отметка ставится в одной колонке по каждому вопросу. "
                "Заполненный бюллетень передаётся секретарю собрания или в правление до окончания голосования.",
                style["small"],
            ),
        ]
        if index < len(owners) - 1:
            story.append(PageBreak())

    doc.build(story)
    return buffer.getvalue()


def build_personal_ballot_pdf(meeting, owner: dict) -> bytes:
    return build_ballots_pdf(meeting, [owner])
