from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.forms import PhoneLoginForm, RegistrationForm
from core.geo import GeocodeError, geocode
from core.models import House, Person, Premise, RegistrationRequest, normalize_phone
from core.services import RegistrationError, approve_registration, notify_staff, reject_registration
from meters.models import Meter, Reading
from meters.services import due_meters, meter_history, summarize_history
from inspections.models import Defect, Inspection
from tickets.models import Ticket
from tickets.services import month_stats
from video.models import Camera


def home(request):
    """Портал домов: карта OSM и список домов под управлением."""
    houses = list(House.objects.all())
    markers = [
        {
            "id": house.pk,
            "title": house.address,
            "city": house.city,
            "lat": float(house.latitude),
            "lon": float(house.longitude),
            "floors": house.floors,
            "apartments": house.apartments_count,
        }
        for house in houses
        if house.has_coords
    ]
    return render(request, "core/home.html", {"houses": houses, "markers": markers})


def house_detail(request, pk):
    house = get_object_or_404(House, pk=pk)
    premises = house.premises.all()
    context = {
        "house": house,
        "apartments": premises.filter(kind=Premise.Kind.APARTMENT).count(),
        "premises_total": premises.count(),
        "meters": Meter.objects.filter(premise__house=house).count(),
        "readings": Reading.objects.filter(meter__premise__house=house).count(),
    }
    return render(request, "core/house_detail.html", context)


@staff_member_required
def house_new(request):
    """Добавление дома: поиск в OSM, затем дозаполнение администратором."""
    context = {}

    if request.method == "POST":
        action = request.POST.get("action")
        city = (request.POST.get("city") or "").strip()
        address = (request.POST.get("address") or "").strip()

        if action == "lookup":
            try:
                found = geocode(address, city)
            except GeocodeError as exc:
                messages.error(request, str(exc))
            else:
                context["found"] = found
                context["city"] = found["city"] or city
                context["address"] = address
                messages.success(request, f"Найдено в OSM: {found['display_name']}")
            context["city"] = context.get("city", city)
            context["address"] = context.get("address", address)

        elif action == "save":
            if not address:
                messages.error(request, "Укажите адрес дома.")
            else:
                house = House.objects.create(
                    name=(request.POST.get("name") or address)[:120],
                    city=city or "Нижний Тагил",
                    address=address,
                    floors=_to_int(request.POST.get("floors"), 1),
                    entrances=_to_int(request.POST.get("entrances"), 1),
                    management=(request.POST.get("management") or "")[:120],
                    latitude=_to_decimal(request.POST.get("latitude")),
                    longitude=_to_decimal(request.POST.get("longitude")),
                    data_source=House.Source.OSM if request.POST.get("latitude") else House.Source.MANUAL,
                )
                missing = house.missing_fields
                message = "Дом добавлен."
                if missing:
                    message += " Дозаполните паспорт: " + ", ".join(missing) + "."
                messages.success(request, message)
                return redirect("house_detail", pk=house.pk)

    return render(request, "core/house_new.html", context)


def _to_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        return None


def login_view(request):
    if request.user.is_authenticated:
        return redirect("my_meters")

    form = PhoneLoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        normalized = normalize_phone(form.cleaned_data["phone"])
        person = Person.objects.select_related("user").filter(phone_normalized=normalized, is_active=True).first()
        if person and person.user:
            login(request, person.user, backend="core.auth.PhoneBackend")
            from video.sso import set_vhs_sso

            house = House.objects.first()
            connection = getattr(house, "vhs", None) if house else None
            response = redirect(request.GET.get("next") or "my_meters")
            return set_vhs_sso(
                response,
                person.user.username,
                "admin" if person.user.is_staff else "viewer",
                secret=connection.sso_secret if connection and connection.sso_secret else None,
            )
        form.add_error("phone", "Номер не найден. Обратитесь в правление ТСЖ.")

    return render(request, "core/login.html", {"form": form, "house": House.objects.first()})


def logout_view(request):
    logout(request)
    return redirect("home")


def register(request):
    if request.user.is_authenticated:
        return redirect("my_meters")

    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        registration = form.save()
        notify_staff(registration)
        messages.success(
            request,
            "Заявка отправлена. Правление проверит данные и подтвердит регистрацию — после этого "
            "вы сможете войти по номеру телефона.",
        )
        return redirect("login")

    return render(request, "core/register.html", {"form": form, "house": House.objects.first()})


@staff_member_required
def desk(request):
    pending = RegistrationRequest.objects.filter(status=RegistrationRequest.Status.PENDING).count()
    open_inspections = Inspection.objects.exclude(status=Inspection.Status.DONE)
    open_defects = Defect.objects.filter(status__in=[Defect.Status.FOUND, Defect.Status.CLAIMED])
    return render(
        request,
        "core/desk.html",
        {
            "pending": pending,
            "due": len(due_meters()),
            "stats": month_stats(),
            "planned_inspections": open_inspections.count(),
            "overdue_inspections": sum(1 for item in open_inspections if item.is_overdue),
            "open_defects": open_defects.count(),
            "critical_defects": open_defects.filter(severity=Defect.Severity.CRITICAL).count(),
            "cameras": Camera.objects.filter(is_active=True).count(),
            "house": House.objects.first(),
        },
    )


@staff_member_required
def registrations(request):
    if request.method == "POST":
        registration = get_object_or_404(RegistrationRequest, pk=request.POST.get("id"))
        action = request.POST.get("action")
        try:
            if action == "approve":
                approve_registration(registration, request.user)
                messages.success(
                    request,
                    f"Заявка {registration.full_name} одобрена — житель может войти по телефону.",
                )
            elif action == "reject":
                reject_registration(registration, request.user, request.POST.get("comment", ""))
                messages.success(request, f"Заявка {registration.full_name} отклонена.")
        except RegistrationError as exc:
            messages.error(request, str(exc))
        return redirect("registrations")

    pending = RegistrationRequest.objects.filter(status=RegistrationRequest.Status.PENDING).order_by("created_at")
    history = (
        RegistrationRequest.objects.exclude(status=RegistrationRequest.Status.PENDING)
        .select_related("reviewed_by")
        .order_by("-reviewed_at")[:20]
    )
    return render(
        request,
        "core/registrations.html",
        {"pending": pending, "history": history, "house": House.objects.first()},
    )


def _person_premises(user):
    person = getattr(user, "person", None)
    if not person:
        return Premise.objects.none()
    return Premise.objects.filter(ownerships__person=person).distinct()


@login_required
def my_meters(request):
    period = date.today().replace(day=1)
    meters = (
        Meter.objects.filter(premise__in=_person_premises(request.user))
        .select_related("premise")
        .order_by("premise__number", "kind")
    )

    rows = []
    for meter in meters:
        rows.append(
            {
                "meter": meter,
                "last": meter.readings.order_by("-period").first(),
                "current": meter.readings.filter(period=period).first(),
                "next_verification": meter.next_verification,
                "state": meter.verification_state,
            }
        )

    return render(
        request,
        "core/my_meters.html",
        {"rows": rows, "period": period, "house": House.objects.first()},
    )


@login_required
def meter_detail(request, pk):
    meter = get_object_or_404(Meter.objects.select_related("premise"), pk=pk)

    if not meter.premise.ownerships.filter(person__user=request.user).exists():
        raise Http404("Прибор не найден")

    summary = summarize_history(meter_history(meter))
    return render(
        request,
        "core/meter_detail.html",
        {
            "meter": meter,
            "summary": summary,
            "last_row": summary["recent"][-1] if summary["recent"] else None,
            "next_verification": meter.next_verification,
            "house": House.objects.first(),
        },
    )


@login_required
@require_POST
def submit_reading(request):
    meter = get_object_or_404(Meter.objects.select_related("premise"), pk=request.POST.get("meter"))

    if not meter.premise.ownerships.filter(person__user=request.user).exists():
        return HttpResponseForbidden("Этот прибор не относится к вашим помещениям.")

    raw = (request.POST.get("value") or "").replace(",", ".").replace(" ", "").strip()
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        messages.error(request, "Не удалось разобрать показание. Введите число, например 123 или 12,4.")
        return redirect("my_meters")

    if value < 0:
        messages.error(request, "Показание не может быть отрицательным.")
        return redirect("my_meters")

    period = date.today().replace(day=1)
    previous = meter.readings.exclude(period=period).order_by("-period").first()

    if previous:
        if value < previous.value:
            messages.error(
                request,
                f"Показание меньше предыдущего ({previous.value}). Проверьте цифры.",
            )
            return redirect("my_meters")
        delta = value - previous.value
        if delta > settings.MAX_MONTHLY_DELTA:
            messages.error(request, f"Расход {delta} слишком большой — проверьте цифры или обратитесь в правление.")
            return redirect("my_meters")

    Reading.objects.update_or_create(
        meter=meter,
        period=period,
        defaults={
            "value": value,
            "source": Reading.Source.RESIDENT,
            "status": Reading.Status.CONFIRMED,
        },
    )
    messages.success(request, f"Показание по прибору {meter.serial} за {period:%m.%Y} принято: {value}.")
    return redirect("my_meters")
