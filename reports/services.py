"""Сводный отчёт по дому за период."""
from calendar import monthrange
from datetime import date, datetime

from django.db.models import Count
from django.utils import timezone

from inspections.models import Defect, Inspection
from meters.models import Meter, Reading
from tickets.models import Ticket
from tickets.services import OPEN_STATUSES


def month_bounds(month: str | None) -> tuple[date, date]:
    """Границы месяца по строке YYYY-MM или текущий месяц."""
    try:
        first = datetime.strptime(month or "", "%Y-%m").date().replace(day=1)
    except ValueError:
        first = date.today().replace(day=1)

    last = date(first.year, first.month, monthrange(first.year, first.month)[1])
    return first, last


def build_report(house, start: date, end: date) -> dict:
    tickets = Ticket.objects.filter(house=house)
    created = tickets.filter(created_at__date__range=(start, end))
    closed = tickets.filter(closed_at__date__range=(start, end), status=Ticket.Status.DONE)

    durations = [
        (ticket.closed_at - ticket.created_at).total_seconds() / 3600
        for ticket in closed.only("created_at", "closed_at")
        if ticket.closed_at
    ]

    defects = Defect.objects.filter(house=house)
    open_defects = defects.filter(status__in=[Defect.Status.FOUND, Defect.Status.CLAIMED])

    inspections = Inspection.objects.filter(house=house)

    active_meters = Meter.objects.filter(premise__house=house, status=Meter.Status.ACTIVE)
    readings_month = date(end.year, end.month, 1)
    submitted = Reading.objects.filter(meter__in=active_meters, period=readings_month).count()
    meters_total = active_meters.count()

    return {
        "start": start,
        "end": end,
        "month": end.replace(day=1),
        "tickets": {
            "created": created.count(),
            "closed": closed.count(),
            "avg_hours": (sum(durations) / len(durations)) if durations else None,
            "overdue_now": tickets.filter(
                status__in=OPEN_STATUSES, due_at__lt=timezone.now()
            ).count(),
            "by_category": [
                {"label": Ticket.Category(row["category"]).label, "total": row["total"]}
                for row in created.values("category").annotate(total=Count("id")).order_by("-total")
            ],
        },
        "defects": {
            "found": defects.filter(found_at__range=(start, end)).count(),
            "claimed": defects.filter(claimed_at__range=(start, end)).count(),
            "fixed": defects.filter(fixed_at__range=(start, end)).count(),
            "verified": defects.filter(verified_at__range=(start, end)).count(),
            "open_now": open_defects.count(),
            "critical_open": open_defects.filter(severity=Defect.Severity.CRITICAL).count(),
            "open_list": list(open_defects.order_by("-found_at")[:5]),
        },
        "inspections": {
            "planned": inspections.filter(planned_date__range=(start, end)).count(),
            "done": inspections.filter(fact_date__range=(start, end)).count(),
            "overdue_now": sum(
                1 for inspection in inspections.exclude(status=Inspection.Status.DONE) if inspection.is_overdue
            ),
        },
        "readings": {
            "meters": meters_total,
            "submitted": submitted,
            "share": round(submitted / meters_total * 100) if meters_total else 0,
        },
    }
