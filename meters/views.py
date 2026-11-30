from datetime import date, datetime

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from core.permissions import desk_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.models import House

from .models import Meter, Reading
from .services import KIND_LABELS, due_meters, meter_owner, send_reminders


def parse_period(raw: str | None) -> date:
    """Период из строки YYYY-MM или первое число текущего месяца."""
    if raw:
        try:
            return datetime.strptime(raw, "%Y-%m").date().replace(day=1)
        except ValueError:
            pass
    return date.today().replace(day=1)


@staff_member_required
def verification(request):
    if request.method == "POST":
        result = send_reminders()
        messages.success(
            request,
            f"Напоминаний отправлено: {result['sent']}, пропущено (уже отправляли): {result['skipped']}.",
        )
        return redirect("verification")

    today = date.today()
    items = []
    for meter, kind in due_meters(today):
        items.append(
            {
                "meter": meter,
                "kind": kind,
                "label": KIND_LABELS[kind],
                "days": (meter.next_verification - today).days,
                "owner": meter_owner(meter),
            }
        )

    groups = [
        {
            "title": "Просрочены",
            "hint": "поверку нужно пройти немедленно",
            "items": [i for i in items if i["kind"] == "expired"],
        },
        {
            "title": "Истекают в 30 дней",
            "hint": "пора записываться в лабораторию",
            "items": [i for i in items if i["kind"] == "due_30"],
        },
        {
            "title": "Истекают в 60 дней",
            "hint": "предупредить заранее",
            "items": [i for i in items if i["kind"] == "due_60"],
        },
    ]

    return render(
        request,
        "meters/verification.html",
        {"groups": groups, "total": len(items), "today": today, "house": House.objects.first()},
    )


@staff_member_required
def export_page(request):
    period = parse_period(request.GET.get("period"))
    count = Reading.objects.filter(period=period).count()
    return render(
        request,
        "meters/export.html",
        {"period": period, "count": count, "house": House.objects.first()},
    )


@staff_member_required
def export_readings(request):
    period = parse_period(request.GET.get("period"))
    readings = list(
        Reading.objects.filter(period=period)
        .select_related("meter__premise", "meter__house")
        .order_by("meter__premise__number", "meter__kind")
    )

    previous_values: dict[int, object] = {}
    meter_ids = {reading.meter_id for reading in readings}
    for row in Reading.objects.filter(meter_id__in=meter_ids, period__lt=period).order_by("meter_id", "-period"):
        previous_values.setdefault(row.meter_id, row.value)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = f"{period:%m.%Y}"

    house = House.objects.first()
    sheet.merge_cells("A1:J1")
    sheet["A1"] = f"Показания приборов учёта за {period:%m.%Y}"
    sheet["A1"].font = Font(size=14, bold=True, color="0F2740")
    sheet["A2"] = f"Дом: {house}" if house else ""
    sheet["A2"].font = Font(size=9, color="6B7C93")

    headers = [
        "Квартира",
        "Прибор",
        "Тариф",
        "Заводской №",
        "Показание",
        "Предыдущее",
        "Расход",
        "Источник",
        "Статус",
        "Передано",
    ]
    header_row = 3
    header_fill = PatternFill("solid", fgColor="0F2740")
    thin = Side(style="thin", color="D6DFEA")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for column, title in enumerate(headers, start=1):
        cell = sheet.cell(row=header_row, column=column, value=title)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    row_index = header_row + 1
    for reading in readings:
        previous = previous_values.get(reading.meter_id)
        delta = (reading.value - previous) if previous is not None else None
        values = [
            reading.meter.premise.number if reading.meter.premise_id else "ОДПУ",
            reading.meter.get_kind_display(),
            reading.get_tariff_display() if reading.tariff else "—",
            reading.meter.serial,
            float(reading.value),
            float(previous) if previous is not None else None,
            float(delta) if delta is not None else None,
            reading.get_source_display(),
            reading.get_status_display(),
            reading.taken_at.strftime("%d.%m.%Y %H:%M"),
        ]
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_index, column=column, value=value)
            cell.border = border
            cell.font = Font(size=10)
            if column in (5, 6, 7):
                cell.number_format = "0.000"
                cell.alignment = Alignment(horizontal="right")
        row_index += 1

    for column, width in enumerate([10, 16, 14, 16, 12, 12, 10, 14, 12, 16], start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width

    sheet.freeze_panes = "A4"
    if readings:
        sheet.auto_filter.ref = f"A3:J{row_index - 1}"

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="readings_{period:%Y-%m}.xlsx"'
    workbook.save(response)
    return response


@desk_required
def desk_meters(request):
    """Проверка приборов, которые завели жители."""
    if request.method == "POST":
        meter = get_object_or_404(Meter, pk=request.POST.get("meter"))
        action = request.POST.get("action")

        if action == "approve":
            meter.review_status = Meter.Review.APPROVED
            meter.reject_reason = ""
            meter.save(update_fields=["review_status", "reject_reason"])
            messages.success(request, f"Прибор №{meter.serial} принят.")
        elif action == "reject":
            meter.review_status = Meter.Review.REJECTED
            meter.reject_reason = (request.POST.get("reason") or "")[:200]
            meter.save(update_fields=["review_status", "reject_reason"])
            messages.warning(request, f"Прибор №{meter.serial} отклонён.")

        return redirect("desk_meters")

    pending = (
        Meter.objects.filter(review_status=Meter.Review.PENDING)
        .select_related("premise", "submitted_by")
        .prefetch_related("documents")
        .order_by("submitted_at")
    )
    recent = (
        Meter.objects.exclude(review_status=Meter.Review.PENDING)
        .select_related("premise")
        .order_by("-id")[:15]
    )

    return render(
        request,
        "meters/desk_meters.html",
        {
            "pending": pending,
            "recent": recent,
            "house": House.objects.first(),
        },
    )
