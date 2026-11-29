from datetime import date

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect, render

from .models import VerificationNotice
from .services import KIND_LABELS, due_meters, meter_owner, send_reminders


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
            "items": [i for i in items if i["kind"] == VerificationNotice.Kind.EXPIRED],
        },
        {
            "title": "Истекают в 30 дней",
            "hint": "пора записываться в лабораторию",
            "items": [i for i in items if i["kind"] == VerificationNotice.Kind.DUE_30],
        },
        {
            "title": "Истекают в 60 дней",
            "hint": "предупредить заранее",
            "items": [i for i in items if i["kind"] == VerificationNotice.Kind.DUE_60],
        },
    ]

    return render(
        request,
        "meters/verification.html",
        {"groups": groups, "total": len(items), "today": today},
    )
