"""Представления модуля актов: подготовка, отправка на подписание, ПЭП."""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.core.mail import send_mail
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.models import House, Person, PortalSettings
from core.permissions import desk_required
from django.contrib.auth.decorators import login_required

from .forms import ActForm, ActItemFormSet, AgreementForm
from .models import Act, ActSignature, Agreement

MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def _house() -> House | None:
    return House.objects.first()


def _first_of_month(value: date) -> date:
    return value.replace(day=1)


@desk_required
def desk_acts(request):
    house = _house()
    acts = (
        Act.objects.filter(house=house)
        .prefetch_related("items", "signatures")
        .order_by("-period", "-id")
    ) if house else Act.objects.none()
    agreement = getattr(house, "signature_agreement", None) if house else None

    return render(
        request,
        "acts/desk_acts.html",
        {"acts": acts, "agreement": agreement, "house": house},
    )


def _save_items(formset):
    formset.save()


@desk_required
def desk_act_new(request):
    house = _house()
    if house is None:
        messages.error(request, "Сначала добавьте дом.")
        return redirect("home")

    portal = PortalSettings.get()
    if request.method == "POST":
        form = ActForm(request.POST, house=house)
        formset = ActItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            act = form.save(commit=False)
            act.house = house
            act.created_by = request.user
            act.contractor_name = act.contractor_name or portal.company_name or house.management
            act.save()
            formset.instance = act
            formset.save()
            messages.success(request, f"Акт № {act.number} создан.")
            return redirect("desk_act", pk=act.pk)
    else:
        form = ActForm(
            house=house,
            initial={
                "period": _first_of_month(date.today()),
                "contractor_name": portal.company_name or house.management,
            },
        )
        formset = ActItemFormSet()

    return render(
        request,
        "acts/act_form.html",
        {"form": form, "formset": formset, "house": house, "act": None},
    )


@desk_required
def desk_act_edit(request, pk):
    act = get_object_or_404(Act, pk=pk)
    if act.status != Act.Status.DRAFT:
        messages.error(request, "Редактировать можно только черновик.")
        return redirect("desk_act", pk=act.pk)

    if request.method == "POST":
        form = ActForm(request.POST, instance=act, house=act.house)
        formset = ActItemFormSet(request.POST, instance=act)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, "Акт обновлён.")
            return redirect("desk_act", pk=act.pk)
    else:
        form = ActForm(instance=act, house=act.house)
        formset = ActItemFormSet(instance=act)

    return render(
        request,
        "acts/act_form.html",
        {"form": form, "formset": formset, "house": act.house, "act": act},
    )


@desk_required
def desk_act(request, pk):
    act = get_object_or_404(
        Act.objects.select_related("house", "representative").prefetch_related("items", "signatures"),
        pk=pk,
    )
    agreement = getattr(act.house, "signature_agreement", None)
    return render(
        request,
        "acts/act_detail.html",
        {"act": act, "agreement": agreement, "debug_code": request.session.pop("act_code", "")},
    )


@desk_required
def desk_act_send(request, pk):
    act = get_object_or_404(Act, pk=pk)
    if request.method != "POST":
        return redirect("desk_act", pk=act.pk)

    agreement = getattr(act.house, "signature_agreement", None)
    if agreement is None or not agreement.is_ready:
        messages.error(request, "Сначала оформите и активируйте соглашение об электронной подписи.")
        return redirect("desk_agreement")
    if not act.representative_id:
        act.representative = agreement.representative
        act.save(update_fields=["representative"])
    if not act.representative_id:
        messages.error(request, "Не выбран представитель собственников.")
        return redirect("desk_act", pk=act.pk)
    if not act.items.exists():
        messages.error(request, "В акте нет ни одной работы.")
        return redirect("desk_act", pk=act.pk)

    code = act.issue_sign_code()
    act.status = Act.Status.SIGNING
    act.save(update_fields=["status", "representative"])

    sent = False
    email = act.representative.email or getattr(getattr(act.representative, "user", None), "email", "")
    if email:
        send_mail(
            subject=f"Акт № {act.number} на подписание",
            message=(
                f"Здравствуйте! Подпишите акт выполненных работ № {act.number} "
                f"за {act.period:%m.%Y}.\nКод подписания: {code}\n"
                f"Откройте портал: {request.build_absolute_uri(reverse('my_acts'))}"
            ),
            from_email=None,
            recipient_list=[email],
            fail_silently=True,
        )
        sent = True

    request.session["act_code"] = "" if sent else code
    messages.success(
        request,
        f"Акт отправлен на подписание. Код {'отправлен представителю на email' if sent else 'для передачи представителю'}: {code}"
        if not sent else "Акт отправлен на подписание, код выслан представителю.",
    )
    return redirect("desk_act", pk=act.pk)


@desk_required
def desk_act_sign_contractor(request, pk):
    act = get_object_or_404(Act, pk=pk)
    if request.method != "POST":
        return redirect("desk_act", pk=act.pk)

    person = getattr(request.user, "person", None)
    ActSignature.objects.get_or_create(
        act=act,
        role=ActSignature.Role.CONTRACTOR,
        defaults={
            "person": person,
            "document_hash": act.content_hash(),
            "ip": request.META.get("REMOTE_ADDR", ""),
            "user_agent": request.META.get("HTTP_USER_AGENT", ""),
        },
    )
    messages.success(request, "Акт подписан со стороны управляющей организации.")
    return redirect("desk_act", pk=act.pk)


@desk_required
def desk_agreement(request):
    house = _house()
    if house is None:
        messages.error(request, "Сначала добавьте дом.")
        return redirect("home")

    agreement = getattr(house, "signature_agreement", None)
    if agreement is None:
        agreement = Agreement(house=house)

    if request.method == "POST":
        form = AgreementForm(request.POST, instance=agreement, house=house)
        if form.is_valid():
            form.save()
            messages.success(request, "Соглашение сохранено.")
            return redirect("desk_agreement")
    else:
        form = AgreementForm(instance=agreement, house=house)

    return render(request, "acts/agreement.html", {"form": form, "agreement": agreement, "house": house})


@login_required
def my_acts(request):
    person = getattr(request.user, "person", None)
    if person is None:
        return render(request, "acts/my_acts.html", {"acts": [], "person": None}, status=200)

    acts = (
        Act.objects.filter(representative=person)
        .exclude(status=Act.Status.DRAFT)
        .prefetch_related("items", "signatures")
        .order_by("-period", "-id")
    )
    agreement = None
    house = House.objects.filter(premises__ownerships__person=person).first()
    if house is not None:
        agreement = getattr(house, "signature_agreement", None)

    return render(
        request,
        "acts/my_acts.html",
        {"acts": acts, "person": person, "agreement": agreement},
    )


@login_required
def my_act_sign(request, pk):
    act = get_object_or_404(
        Act.objects.prefetch_related("items", "signatures"), pk=pk
    )
    person = getattr(request.user, "person", None)
    if person is None or act.representative_id != person.pk:
        raise Http404("Акт не найден")

    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        try:
            act.sign(
                person=person,
                ip=request.META.get("REMOTE_ADDR", ""),
                user_agent=request.META.get("HTTP_USER_AGENT", ""),
                code=code,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("my_act_sign", pk=act.pk)

        messages.success(request, f"Акт № {act.number} подписан.")
        return redirect("my_acts")

    return render(request, "acts/my_act_sign.html", {"act": act, "person": person})


def _can_view_act(user, act: Act) -> bool:
    person = getattr(user, "person", None)
    if person and act.representative_id == person.pk:
        return True
    return bool(user.is_staff or getattr(person, "can_use_desk", False))


@login_required
def act_print(request, pk):
    act = get_object_or_404(
        Act.objects.select_related("house").prefetch_related("items", "signatures"), pk=pk
    )
    if not _can_view_act(request.user, act):
        return HttpResponseForbidden("Нет доступа к акту.")

    period = act.period
    return render(
        request,
        "acts/act_print.html",
        {
            "act": act,
            "house": act.house,
            "month_name": MONTHS[period.month - 1],
            "signatures": act.signatures.all(),
        },
    )
