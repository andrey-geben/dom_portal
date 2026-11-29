from datetime import date
from itertools import groupby

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render

from core.models import House

from .models import Defect, Element, Inspection, InspectionItem
from .services import build_checklist


@staff_member_required
def desk_inspections(request):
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
