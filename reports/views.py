from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from core.models import House

from .services import build_report, month_bounds


@staff_member_required
def desk_report(request):
    house = House.objects.first()
    start, end = month_bounds(request.GET.get("month"))
    report = build_report(house, start, end) if house else None

    return render(
        request,
        "reports/desk_report.html",
        {"report": report, "house": house, "month_value": f"{end:%Y-%m}"},
    )


def public_report(request):
    """Отчёт для жителей: только сводные цифры, без имён и подрядчиков."""
    house = House.objects.first()
    start, end = month_bounds(request.GET.get("month"))
    report = build_report(house, start, end) if house else None

    return render(
        request,
        "reports/public_report.html",
        {"report": report, "house": house, "month_value": f"{end:%Y-%m}"},
    )
