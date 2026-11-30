"""Печатная форма журнала заявок АДС (PDF)."""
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


def build_journal_pdf(tickets, house, year: int, month: int) -> bytes:
    style = styles()
    base = style["base"]
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Журнал заявок АДС {month:02d}.{year}",
    )

    story = [
        Paragraph("Журнал заявок аварийно-диспетчерской службы", style["title"]),
        Paragraph(
            f"{house} · {MONTHS[month - 1]} {year} г. · заявок: {len(tickets)}", style["sub"]
        ),
        Spacer(1, 8),
    ]

    rows = [[
        "№", "Дата и время", "Заявитель", "Содержание", "Характер",
        "Решение", "Срок", "Исполнитель", "Статус", "Закрыта",
    ]]
    for ticket in tickets:
        rows.append([
            ticket.number or str(ticket.pk),
            ticket.created_at.strftime("%d.%m.%Y %H:%M"),
            ticket.author.full_name if ticket.author_id else "",
            Paragraph((ticket.title or ticket.description or "")[:160], base),
            ticket.get_category_display(),
            Paragraph((ticket.resolution or "")[:120], base),
            ticket.due_at.strftime("%d.%m.%Y %H:%M") if ticket.due_at else "",
            ticket.assigned_to or "",
            ticket.get_status_display(),
            ticket.closed_at.strftime("%d.%m.%Y %H:%M") if ticket.closed_at else "",
        ])

    table = Table(
        rows,
        colWidths=[14 * mm, 26 * mm, 40 * mm, 58 * mm, 26 * mm, 46 * mm, 26 * mm, 30 * mm, 26 * mm, 26 * mm],
        repeatRows=1,
    )
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
    ]))
    story += [table, Spacer(1, 10)]

    story.append(Paragraph(
        "Журнал ведётся в электронной форме в информационной системе управляющей организации "
        "(п. 17(1) Правил № 416). Каждая запись фиксируется автоматически с датой и временем; "
        "изменения статусов сохраняются в журнале событий. При проверке журнал выгружается "
        "в печатной форме с нумерацией страниц и подписью ответственного лица.",
        style["small"],
    ))
    story += [Spacer(1, 16)]
    story.append(Paragraph(
        "Ответственный за ведение журнала: ______________________ / ____________________",
        base,
    ))
    story.append(Paragraph("Дата: «____» ______________ 20___ г.", base))

    doc.build(story)
    return buffer.getvalue()
