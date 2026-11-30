"""Представления реестра ключей."""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.audit import log
from core.models import House
from core.permissions import desk_required

from .forms import IssueForm, KeyForm, StorageForm
from .models import Key, KeyIssue, StoragePlace
from .pdf import build_journal_pdf


def _house():
    return House.objects.first()


@desk_required
def desk_keys(request):
    house = _house()
    status = request.GET.get("status", "")
    kind = request.GET.get("kind", "")
    query = (request.GET.get("q") or "").strip()

    keys = Key.objects.select_related("storage_place", "responsible").filter(house=house)
    if status:
        keys = keys.filter(status=status)
    if kind:
        keys = keys.filter(kind=kind)
    if query:
        keys = keys.filter(code__icontains=query) | keys.filter(title__icontains=query)

    open_issues = KeyIssue.objects.filter(key__house=house, returned_at__isnull=True)
    overdue = [issue for issue in open_issues if issue.is_overdue]

    return render(
        request,
        "keys/desk_keys.html",
        {
            "keys": keys,
            "house": house,
            "status": status,
            "kind": kind,
            "query": query,
            "kinds": Key.Kind.choices,
            "statuses": Key.Status.choices,
            "stats": {
                "total": Key.objects.filter(house=house).count(),
                "storage": Key.objects.filter(house=house, status=Key.Status.STORAGE).count(),
                "issued": Key.objects.filter(house=house, status=Key.Status.ISSUED).count(),
                "lost": Key.objects.filter(house=house, status=Key.Status.LOST).count(),
                "overdue": len(overdue),
            },
            "overdue": overdue,
            "storages": StoragePlace.objects.filter(house=house),
        },
    )


@desk_required
def desk_key_new(request):
    house = _house()
    if house is None:
        messages.error(request, "Сначала добавьте дом.")
        return redirect("home")

    if request.method == "POST":
        form = KeyForm(request.POST, house=house)
        if form.is_valid():
            key = form.save(commit=False)
            key.house = house
            key.save()
            log(request, "create", key, note="Реестр ключей: добавлен ключ")
            messages.success(request, f"Ключ {key.code} добавлен в реестр.")
            return redirect("desk_keys")
    else:
        form = KeyForm(house=house)

    return render(request, "keys/key_form.html", {"form": form, "key": None, "house": house})


@desk_required
def desk_key_edit(request, pk):
    key = get_object_or_404(Key, pk=pk)
    if request.method == "POST":
        form = KeyForm(request.POST, instance=key, house=key.house)
        if form.is_valid():
            form.save()
            messages.success(request, "Ключ обновлён.")
            return redirect("desk_key", pk=key.pk)
    else:
        form = KeyForm(instance=key, house=key.house)

    return render(request, "keys/key_form.html", {"form": form, "key": key, "house": key.house})


@desk_required
def desk_key(request, pk):
    key = get_object_or_404(
        Key.objects.select_related("storage_place", "responsible").prefetch_related("issues"), pk=pk
    )
    issue_form = IssueForm(initial={"planned_return_at": timezone.now() + timezone.timedelta(days=1)})
    return render(
        request,
        "keys/key_detail.html",
        {"key": key, "form": issue_form, "issues": key.issues.select_related("person")},
    )


@desk_required
def desk_key_issue(request, pk):
    key = get_object_or_404(Key, pk=pk)
    if request.method != "POST":
        return redirect("desk_key", pk=key.pk)
    if key.status != Key.Status.STORAGE:
        messages.error(request, "Ключ нельзя выдать: он не на хранении.")
        return redirect("desk_key", pk=key.pk)

    form = IssueForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Заполните, кому выдаётся ключ.")
        return redirect("desk_key", pk=key.pk)

    issue = form.save(commit=False)
    issue.key = key
    issue.issued_by = request.user
    issue.save()

    key.status = Key.Status.ISSUED
    key.save(update_fields=["status", "updated_at"])
    log(request, "update", key, note=f"Ключ выдан: {issue.issued_to}")
    messages.success(request, f"Ключ {key.code} выдан. Запись добавлена в журнал.")
    return redirect("desk_key", pk=key.pk)


@desk_required
def desk_key_return(request, pk):
    key = get_object_or_404(Key, pk=pk)
    if request.method != "POST":
        return redirect("desk_key", pk=key.pk)

    issue = key.issues.filter(returned_at__isnull=True).order_by("-issued_at").first()
    if issue is None:
        messages.error(request, "Открытых выдач по ключу нет.")
        return redirect("desk_key", pk=key.pk)

    issue.returned_at = timezone.now()
    issue.returned_to = request.user
    issue.comment = ((issue.comment + " ").strip() + (request.POST.get("comment") or ""))[:200]
    issue.save(update_fields=["returned_at", "returned_to", "comment"])

    key.status = Key.Status.STORAGE
    key.save(update_fields=["status", "updated_at"])
    log(request, "update", key, note="Ключ возвращён")
    messages.success(request, f"Ключ {key.code} возвращён на хранение.")
    return redirect("desk_key", pk=key.pk)


@desk_required
def desk_storages(request):
    house = _house()
    if request.method == "POST":
        form = StorageForm(request.POST)
        if form.is_valid():
            storage = form.save(commit=False)
            storage.house = house
            storage.save()
            messages.success(request, "Место хранения добавлено.")
            return redirect("desk_storages")
    else:
        form = StorageForm()

    return render(
        request,
        "keys/storages.html",
        {"form": form, "storages": StoragePlace.objects.filter(house=house).select_related("responsible")},
    )


@desk_required
def key_journal(request):
    house = _house()
    today = date.today()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
    except (TypeError, ValueError):
        year, month = today.year, today.month
    year = max(2000, min(year, 2100))
    month = max(1, min(month, 12))

    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    issues = (
        KeyIssue.objects.select_related("key", "person", "issued_by", "returned_to")
        .filter(key__house=house, issued_at__date__gte=start, issued_at__date__lt=end)
        .order_by("issued_at")
    )

    if request.GET.get("format") == "pdf":
        content = build_journal_pdf(issues, house, year, month)
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="keys-{year}-{month:02d}.pdf"'
        return response

    return render(
        request,
        "keys/key_journal.html",
        {"issues": issues, "house": house, "year": year, "month": month},
    )
