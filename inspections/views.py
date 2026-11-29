from datetime import date
from itertools import groupby

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render

from core.models import House

from .forms import DefectForm
from .models import Defect, Element, Inspection, InspectionItem
from .services import (
    build_checklist,
    claim_defect,
    mark_defect_fixed,
    plan_year,
    upcoming_inspections,
    verify_defect,
)


@staff_member_required
def desk_inspections(request):
    if request.method == "POST" and request.POST.get("action") == "plan":
        house = House.objects.first()
        year = date.today().year + 1
        created = plan_year(house, year)
        messages.success(request, f"План на {year} год: создано осмотров — {len(created)}.")
        return redirect("desk_inspections")

    inspections = Inspection.objects.select_related("house").order_by("-planned_date")

    status_filter = request.GET.get("status", "")
    if status_filter:
        inspections = inspections.filter(status=status_filter)

    planned = Inspection.objects.filter(status=Inspection.Status.PLANNED).count()
    overdue = sum(1 for item in Inspection.objects.exclude(status=Inspection.Status.DONE) if item.is_overdue)

    return render(
        request,
        "inspections/desk_inspections.html",
        {
            "inspections": inspections,
            "status_filter": status_filter,
            "planned": planned,
            "overdue": overdue,
            "upcoming": upcoming_inspections().count(),
            "nearest": Inspection.objects.filter(status=Inspection.Status.PLANNED)
            .order_by("planned_date")
            .first(),
            "next_year": date.today().year + 1,
            "statuses": Inspection.Status.choices,
            "house": House.objects.first(),
        },
    )


@staff_member_required
def desk_inspection(request, pk):
    inspection = get_object_or_404(Inspection.objects.select_related("house"), pk=pk)
    build_checklist(inspection)

    if request.method == "POST":
        _save_results(request, inspection)

        defect_item_id = request.POST.get("defect_item")
        action = request.POST.get("action")

        if defect_item_id:
            item = get_object_or_404(InspectionItem, pk=defect_item_id, inspection=inspection)
            Defect.objects.create(
                house=inspection.house,
                inspection=inspection,
                element=item.element,
                title=item.question,
                description=item.comment,
                severity=Defect.Severity.MEDIUM,
                found_at=date.today(),
            )
            item.result = InspectionItem.Result.DEFECT
            item.save(update_fields=["result"])
            messages.success(request, f"Дефект создан: {item.question}. Открыть можно в разделе «Дефекты».")
        elif action == "finish":
            pending = inspection.items.filter(result=InspectionItem.Result.PENDING).count()
            if pending:
                messages.error(request, f"Осталось проверить пунктов: {pending}. Отметьте каждый пункт.")
            else:
                inspection.status = Inspection.Status.DONE
                inspection.fact_date = date.today()
                inspection.save(update_fields=["status", "fact_date"])
                messages.success(request, "Осмотр завершён.")
        else:
            messages.success(request, "Результаты сохранены.")

        return redirect("desk_inspection", pk=inspection.pk)

    items = list(inspection.items.all())
    groups = [
        {"element": Element(element).label, "items": list(chunk)}
        for element, chunk in groupby(items, key=lambda item: item.element)
    ]

    return render(
        request,
        "inspections/desk_inspection.html",
        {
            "inspection": inspection,
            "groups": groups,
            "results": InspectionItem.Result.choices,
            "defects": inspection.defects.all(),
            "house": House.objects.first(),
        },
    )


def _save_results(request, inspection: Inspection) -> None:
    for item in inspection.items.all():
        result = request.POST.get(f"result_{item.id}")
        comment = (request.POST.get(f"comment_{item.id}") or "")[:200]
        if result not in dict(InspectionItem.Result.choices):
            continue
        if item.result != result or item.comment != comment:
            item.result = result
            item.comment = comment
            item.save(update_fields=["result", "comment"])


@staff_member_required
def inspection_act(request, pk):
    inspection = get_object_or_404(Inspection.objects.select_related("house"), pk=pk)
    items = list(inspection.items.all())
    groups = [
        {"element": Element(element).label, "items": list(chunk)}
        for element, chunk in groupby(items, key=lambda item: item.element)
    ]
    return render(
        request,
        "inspections/act.html",
        {
            "inspection": inspection,
            "groups": groups,
            "defects": inspection.defects.all(),
            "house": inspection.house,
        },
    )


@staff_member_required
def desk_defects(request):
    status_filter = request.GET.get("status", "open")
    severity = request.GET.get("severity", "")
    element = request.GET.get("element", "")

    defects = Defect.objects.select_related("inspection")

    if status_filter == "open":
        defects = defects.filter(status__in=[Defect.Status.FOUND, Defect.Status.CLAIMED])
    elif status_filter != "all":
        defects = defects.filter(status=status_filter)

    if severity:
        defects = defects.filter(severity=severity)
    if element:
        defects = defects.filter(element=element)

    defects = defects.order_by("-found_at")

    open_defects = Defect.objects.filter(status__in=[Defect.Status.FOUND, Defect.Status.CLAIMED])
    return render(
        request,
        "inspections/desk_defects.html",
        {
            "defects": defects,
            "status_filter": status_filter,
            "severity": severity,
            "element": element,
            "statuses": Defect.Status.choices,
            "severities": Defect.Severity.choices,
            "elements": Element.choices,
            "open_count": open_defects.count(),
            "critical_count": open_defects.filter(severity=Defect.Severity.CRITICAL).count(),
            "house": House.objects.first(),
        },
    )


@staff_member_required
def desk_defect(request, pk):
    defect = get_object_or_404(Defect.objects.select_related("inspection"), pk=pk)

    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "claim":
                claim_defect(defect, request.POST.get("contractor", ""))
            elif action == "fix":
                mark_defect_fixed(defect)
            elif action == "verify":
                verify_defect(defect)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Статус дефекта обновлён.")
        return redirect("desk_defect", pk=defect.pk)

    return render(
        request,
        "inspections/desk_defect.html",
        {"defect": defect, "house": House.objects.first()},
    )


@staff_member_required
def create_defect(request):
    house = House.objects.first()
    form = DefectForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        defect = form.save(commit=False)
        defect.house = house
        defect.status = Defect.Status.FOUND
        defect.found_at = date.today()
        defect.save()
        messages.success(request, "Дефект добавлен.")
        return redirect("desk_defects")

    return render(request, "inspections/defect_new.html", {"form": form, "house": house})
