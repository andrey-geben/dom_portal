from datetime import date
import base64
import binascii
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from core.permissions import desk_required
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.forms import PhoneLoginForm, RegistrationForm
from core.geo import GeocodeError, geocode
from core.models import House, Person, PortalSettings, Premise, RegistrationRequest, normalize_phone
from core.services import (
    RegistrationError,
    approve_registration,
    notify_staff,
    reject_registration,
    send_to_staff,
)
from meters.forms import MeterSubmitForm
from meters.models import Meter, MeterDocument, Reading
from meters.services import due_meters, meter_history, summarize_history
from inspections.models import Defect, Inspection
from tickets.models import Ticket
from tickets.services import month_stats
from video.models import Camera


def home(request):
    """Портал домов: карта Яндекс.Карт и список домов под управлением."""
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
    portal = PortalSettings.get()
    house = houses[0] if houses else None
    contacts = {
        "name": portal.company_name or (house.management if house else ""),
        "phone": portal.company_phone or (house.management_phone if house else ""),
        "email": portal.company_email or (house.management_email if house else ""),
        "hours": portal.company_hours or (house.management_hours if house else ""),
        "address": portal.company_address
        or (f"{house.city}, {house.address}" if house else ""),
        "emergency": portal.emergency_phone or (house.emergency_phone if house else ""),
    }

    return render(
        request,
        "core/home.html",
        {
            "houses": houses,
            "markers": markers,
            "house": house,
            "company_name": contacts["name"],
            "contacts": contacts,
            "yandex_key": portal.yandex_maps_api_key,
        },
    )


def about(request):
    return render(request, "core/about.html", {"house": House.objects.first()})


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
    """Добавление дома: поиск адреса на карте, затем дозаполнение администратором."""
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
                messages.success(request, f"Найдено: {found['display_name']}")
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


@desk_required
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
            "pending_meters": Meter.objects.filter(review_status=Meter.Review.PENDING).count(),
            "cameras": Camera.objects.filter(is_active=True).count(),
            "house": House.objects.first(),
        },
    )


@desk_required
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
                "last": meter.readings.filter(tariff="").order_by("-period").first(),
                "current": meter.readings.filter(period=period, tariff="").first(),
                "last_t1": meter.readings.filter(tariff="t1").order_by("-period").first(),
                "last_t2": meter.readings.filter(tariff="t2").order_by("-period").first(),
                "current_t1": meter.readings.filter(period=period, tariff="t1").first(),
                "current_t2": meter.readings.filter(period=period, tariff="t2").first(),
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
def add_meter(request):
    """Житель заводит свой прибор учёта с фото и документами."""
    person = getattr(request.user, "person", None)
    if person is None:
        return render(
            request,
            "meters/need_resident.html",
            {"house": House.objects.first()},
            status=200,
        )

    form = MeterSubmitForm(person, request.POST or None, request.FILES or None)

    oversized = [f.name for f in request.FILES.getlist("documents") if f.size > 10 * 1024 * 1024]
    if oversized:
        messages.error(request, "Файлы больше 10 МБ: " + ", ".join(oversized) + ". Сожмите документ.")
        return render(request, "meters/add_meter.html", {"form": form, "house": House.objects.first()})

    if request.method == "POST" and form.is_valid():
        meter = form.save(commit=False)
        meter.review_status = Meter.Review.PENDING
        meter.submitted_by = person
        meter.submitted_at = timezone.now()
        meter.status = Meter.Status.ACTIVE
        if meter.kind != Meter.Kind.ELECTRICITY:
            meter.is_two_tariff = False
        photo = form.cleaned_data.get("photo")
        if photo:
            meter.photo = photo
        meter.save()

        for uploaded in request.FILES.getlist("documents"):
            MeterDocument.objects.create(
                meter=meter,
                file=uploaded,
                title=uploaded.name[:200],
                uploaded_by=person,
            )

        send_to_staff(
            "Новый прибор учёта на проверке",
            (
                f"{person.full_name} заявил прибор {meter.get_kind_display()} №{meter.serial} "
                f"в кв. {meter.premise.number if meter.premise_id else '—'}.\n"
                f"Проверить: /desk/meters/"
            ),
        )
        messages.success(
            request,
            "Прибор отправлен на проверку. Правление сверит данные и документы, "
            "после этого по прибору можно будет подавать показания.",
        )
        return redirect("my_meters")

    return render(request, "meters/add_meter.html", {"form": form, "house": House.objects.first()})


@login_required
def scan_meter(request, pk):
    """Съёмка счётчика камерой телефона и распознавание цифр."""
    meter = get_object_or_404(Meter.objects.select_related("premise"), pk=pk)

    if not meter.premise_id or not meter.premise.ownerships.filter(person__user=request.user).exists():
        raise Http404("Прибор не найден")

    period = date.today().replace(day=1)
    last = meter.readings.filter(tariff="").order_by("-period").first()

    def previous_for(tariff: str):
        row = (
            meter.readings.filter(tariff=tariff)
            .exclude(period=period)
            .order_by("-period")
            .first()
        )
        return str(row.value) if row else ""

    previous_map = {
        "": previous_for(""),
        "t1": previous_for("t1"),
        "t2": previous_for("t2"),
    }

    return render(
        request,
        "core/scan_meter.html",
        {
            "meter": meter,
            "last": last,
            "period": period,
            "mode": request.GET.get("mode", ""),
            "previous_json": json.dumps(previous_map),
            "max_delta": settings.MAX_MONTHLY_DELTA,
            "house": House.objects.first(),
        },
    )


@login_required
def meter_detail(request, pk):
    meter = get_object_or_404(Meter.objects.select_related("premise"), pk=pk)

    if meter.premise_id is None or not meter.premise.ownerships.filter(person__user=request.user).exists():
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


def _decode_photo(data: str):
    """Снимок табло из data-URL: сохраняем только то, что было в рамке."""
    if not data or not data.startswith("data:image/"):
        return None
    try:
        _, payload = data.split(",", 1)
        raw = base64.b64decode(payload)
    except (ValueError, binascii.Error):
        return None

    if len(raw) < 200 or len(raw) > 800_000:
        return None

    name = f"reading_{timezone.now():%Y%m%d_%H%M%S}.jpg"
    return ContentFile(raw, name=name)


@login_required
@require_POST
def submit_reading(request):
    meter = get_object_or_404(Meter.objects.select_related("premise"), pk=request.POST.get("meter"))

    if not meter.premise_id or not meter.premise.ownerships.filter(person__user=request.user).exists():
        return HttpResponseForbidden("Этот прибор не относится к вашим помещениям.")

    if not meter.is_approved:
        messages.error(request, "Прибор ещё не принят правлением — показания по нему пока не принимаются.")
        return redirect("my_meters")

    raw = (request.POST.get("value") or "").replace(",", ".").replace(" ", "").strip()
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        messages.error(request, "Не удалось разобрать показание. Введите число, например 123 или 12,4.")
        return redirect("my_meters")

    if value < 0:
        messages.error(request, "Показание не может быть отрицательным.")
        return redirect("my_meters")

    tariff = (request.POST.get("tariff") or "").strip()
    if not meter.is_two_tariff or tariff not in dict(Reading.Tariff.choices):
        tariff = ""

    period = date.today().replace(day=1)
    previous = (
        meter.readings.filter(tariff=tariff).exclude(period=period).order_by("-period").first()
    )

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

    photo_file = _decode_photo(request.POST.get("photo_data", ""))

    Reading.objects.update_or_create(
        meter=meter,
        period=period,
        tariff=tariff,
        defaults={
            "value": value,
            "source": Reading.Source.RESIDENT,
            "status": Reading.Status.CONFIRMED,
            "photo": photo_file or "",
        },
    )
    tariff_label = f" ({Reading.Tariff(tariff).label})" if tariff else ""
    messages.success(
        request,
        f"Показание по прибору {meter.serial}{tariff_label} за {period:%m.%Y} принято: {value}.",
    )
    return redirect("my_meters")
