"""Протокол ОСС и реестр проголосовавших в PDF."""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.pdf import FONT, FONT_BOLD, styles


def _quorum(meeting) -> tuple[Decimal, Decimal, float]:
    voted = sum((vote.area for vote in meeting.votes.filter(is_valid=True)), Decimal("0"))
    total = meeting.total_weight()
    percent = float(voted / total * 100) if total else 0.0
    return voted, total, percent


def build_protocol_pdf(meeting) -> bytes:
    style = styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"Протокол ОСС № {meeting.protocol_number or meeting.pk}",
    )

    voted, total, percent = _quorum(meeting)
    story = [
        Paragraph("Протокол общего собрания собственников помещений", style["title"]),
        Paragraph(f"{meeting.house} · {meeting.title}", style["sub"]),
        Spacer(1, 8),
        Paragraph(
            f"Форма проведения: {meeting.get_form_display()}. "
            f"Номер протокола: {meeting.protocol_number or '—'}, "
            f"дата: {meeting.protocol_date:%d.%m.%Y}" if meeting.protocol_date else
            f"Форма проведения: {meeting.get_form_display()}. Номер протокола: {meeting.protocol_number or '—'}.",
            style["base"],
        ),
        Paragraph(
            f"Инициатор: {meeting.initiator or '—'}. "
            f"Голосование: {meeting.opens_at:%d.%m.%Y %H:%M} — {meeting.closes_at:%d.%m.%Y %H:%M}.",
            style["base"],
        ),
        Spacer(1, 6),
        Paragraph(
            f"Кворум: проголосовало {voted:.1f} м² из {total:.1f} м² ({percent:.1f} %). "
            + ("Собрание правомочно." if percent >= 50 else "Кворум не набран."),
            style["base"],
        ),
        Spacer(1, 8),
    ]

    rows = [["№", "Вопрос", "За", "Против", "Воздерж.", "Решение"]]
    for item in meeting.items.all():
        result = item.results()
        rows.append([
            str(item.order),
            Paragraph(item.title, style["base"]),
            f"{result['for']} ({result['area_for']:.1f} м²)",
            f"{result['against']} ({result['area_against']:.1f} м²)",
            f"{result['abstain']} ({result['area_abstain']:.1f} м²)",
            item.decision,
        ])

    table = Table(rows, colWidths=[10 * mm, 76 * mm, 24 * mm, 24 * mm, 24 * mm, 24 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [table, Spacer(1, 12)]

    if meeting.decision_note:
        story.append(Paragraph(f"Итоговое решение: {meeting.decision_note}", style["base"]))
        story.append(Spacer(1, 10))

    story += [
        Paragraph("Подписи", style["h2"]),
        Spacer(1, 6),
        Paragraph("Председатель собрания: ______________________ / ____________________", style["base"]),
        Paragraph("Секретарь собрания: ______________________ / ____________________", style["base"]),
        Spacer(1, 10),
        Paragraph(
            "Протокол сформирован автоматически по результатам электронного голосования. "
            "Волеизъявления зафиксированы с идентификацией через ЕСИА, датой, временем и контрольной суммой.",
            style["small"],
        ),
    ]

    doc.build(story)
    return buffer.getvalue()


def build_registry_pdf(meeting) -> bytes:
    style = styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=12 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm,
        title=f"Реестр проголосовавших ОСС {meeting.pk}",
    )

    votes = meeting.votes.filter(is_valid=True).select_related("person", "item").order_by("person__full_name")
    owner_premises: dict[int, list[str]] = {}
    for ownership in meeting.eligible_owners():
        owner_premises[ownership["person"].pk] = ownership["premises"]

    story = [
        Paragraph("Реестр собственников, проголосовавших на ОСС", style["title"]),
        Paragraph(f"{meeting.house} · {meeting.title}", style["sub"]),
        Spacer(1, 8),
    ]

    rows = [["ФИО", "Помещения", "Площадь, м²", "Вопрос", "Решение", "Дата", "Способ"]]
    for vote in votes:
        rows.append([
            Paragraph(vote.person.full_name, style["base"]),
            ", ".join(owner_premises.get(vote.person_id, [])),
            f"{vote.area:.1f}",
            str(vote.item.order),
            vote.get_choice_display(),
            vote.cast_at.strftime("%d.%m.%Y %H:%M"),
            vote.method,
        ])

    table = Table(rows, colWidths=[52 * mm, 30 * mm, 20 * mm, 14 * mm, 22 * mm, 28 * mm, 18 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe5d2")),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [table, Spacer(1, 10)]
    story.append(Paragraph(
        "Реестр сформирован автоматически. Каждый голос содержит контрольную сумму волеизъявления.",
        style["small"],
    ))

    doc.build(story)
    return buffer.getvalue()
