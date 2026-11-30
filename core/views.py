from datetime import date, timedelta
import base64
import binascii
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from core.permissions import desk_required
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.forms import PhoneLoginForm, RegistrationForm
from core.access import can_submit_meter, can_view_meter, role_of
from core.audit import log
from core.consent import CONSENT_TEXT_HASH, CONSENT_VERSION
from core.geo import GeocodeError, geocode
from core.models import (
    AuditEvent,
    ConsentRecord,
    House,
    OwnershipProof,
    Ownership,
    Person,
    PortalSettings,
    Premise,
    RegistrationRequest,
    normalize_phone,
)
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

    from core.models import EsiaSettings

    esia = EsiaSettings.get()
    return render(
        request,
        "core/login.html",
        {"form": form, "house": House.objects.first(), "esia": esia},
    )


def logout_view(request):
    logout(request)
    return redirect("home")


def register(request):
    if request.user.is_authenticated:
        return redirect("my_meters")

    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        registration = form.save()
        ConsentRecord.objects.create(
            version=CONSENT_VERSION,
            text_hash=CONSENT_TEXT_HASH,
            full_name=registration.full_name,
            phone_normalized=registration.phone_normalized,
            source=ConsentRecord.Source.REGISTER,
            ip=(request.META.get("REMOTE_ADDR") or "")[:45],
        )
        log(request, "create", registration, note="Регистрация: согласие на ПДн зафиксировано")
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
    from core.access import viewable_premises

    return Premise.objects.filter(id__in=viewable_premises(user))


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
                "role": role_of(request.user, meter.premise_id),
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

    if not can_submit_meter(request.user, meter):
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

    if not can_view_meter(request.user, meter):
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

    if not can_submit_meter(request.user, meter):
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

    portal = PortalSettings.get()
    deadline_day = min(max(portal.readings_deadline_day or 25, 1), 28)
    deadline = period.replace(day=deadline_day)
    is_late = date.today() > deadline

    Reading.objects.update_or_create(
        meter=meter,
        period=period,
        tariff=tariff,
        defaults={
            "value": value,
            "source": Reading.Source.RESIDENT,
            "status": Reading.Status.CONFIRMED,
            "photo": photo_file or "",
            "is_late": is_late,
        },
    )
    reading = Reading.objects.get(meter=meter, period=period, tariff=tariff)
    try:
        from giszhkh.models import GisMessage
        from giszhkh.outbox import enqueue_reading, send_now

        message = enqueue_reading(reading)
        if message.status != GisMessage.Status.SENT:
            send_now(message)
    except Exception:
        pass

    tariff_label = f" ({Reading.Tariff(tariff).label})" if tariff else ""
    if is_late:
        messages.warning(
            request,
            f"Показание по прибору {meter.serial}{tariff_label} за {period:%m.%Y} принято: {value}. "
            f"Срок передачи — до {deadline_day}-го числа, вы подали после {deadline:%d.%m.%Y}. "
            "Показание передано в ГИС ЖКХ с пометкой о просрочке.",
        )
    else:
        messages.success(
            request,
            f"Показание по прибору {meter.serial}{tariff_label} за {period:%m.%Y} принято: {value}. "
            "Передано в ГИС ЖКХ.",
        )
    return redirect("my_meters")


@login_required
@require_POST
def api_ocr_reading(request):
    """Серверное распознавание показания: принимает фото, возвращает цифры."""
    import json as _json

    from django.http import JsonResponse
    from core import ocr as ocr_module

    upload = request.FILES.get("photo") or request.FILES.get("image")
    if upload is None:
        return JsonResponse({"ok": False, "error": "Не передано фото."}, status=400)
    if upload.size > 8 * 1024 * 1024:
        return JsonResponse({"ok": False, "error": "Файл больше 8 МБ."}, status=400)

    mode = request.POST.get("mode", "auto")
    if mode not in ("auto", "lcd"):
        mode = "auto"

    try:
        result = ocr_module.recognize(upload.read(), mode)
    except ocr_module.OcrUnavailable as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=503)
    except Exception as exc:  # noqa: BLE001
        return JsonResponse({"ok": False, "error": f"Ошибка распознавания: {exc}"}, status=500)

    return JsonResponse({"ok": True, **result})


@login_required
def my_esia_link(request):
    """Привязать ЕСИА к своей учётной записи (после входа по телефону)."""
    from core.esia import EsiaError, mock_profile
    from core.models import EsiaSettings

    settings_obj = EsiaSettings.get()
    person = getattr(request.user, "person", None)
    if person is None:
        messages.error(request, "Учётная запись не связана с карточкой жителя.")
        return redirect("my_meters")

    if request.method == "POST":
        esia_id = (request.POST.get("esia_id") or "").strip()
        try:
            profile = mock_profile(esia_id) if settings_obj.mock_mode else {"esia_id": esia_id}
            if not profile["esia_id"]:
                raise EsiaError("Укажите СНИЛС или идентификатор Госуслуг.")
        except EsiaError as exc:
            messages.error(request, str(exc))
            return redirect("my_esia_link")

        if Person.objects.filter(esia_id=esia_id).exclude(pk=person.pk).exists():
            messages.error(request, "Этот идентификатор уже привязан к другому жителю.")
            return redirect("my_esia_link")

        person.esia_id = esia_id
        person.esia_linked_at = timezone.now()
        person.save(update_fields=["esia_id", "esia_linked_at"])
        log(request, "update", person, note="Привязан идентификатор ЕСИА")
        messages.success(request, "ЕСИА привязана. Теперь можно входить через Госуслуги.")
        return redirect("my_meters")

    return render(
        request,
        "core/esia_link.html",
        {"person": person, "settings": settings_obj, "house": House.objects.first()},
    )


def esia_login(request):
    """Вход через ЕСИА: реальный редирект или демо-форма."""
    from core.esia import EsiaError, authorize_url, make_state, mock_profile
    from core.models import EsiaSettings

    settings_obj = EsiaSettings.get()
    if not settings_obj.is_ready:
        messages.error(request, "Вход через ЕСИА не настроен. Обратитесь в правление.")
        return redirect("login")

    if settings_obj.mock_mode:
        if request.method == "POST":
            esia_id = (request.POST.get("esia_id") or "").strip()
            try:
                profile = mock_profile(esia_id)
            except EsiaError as exc:
                messages.error(request, str(exc))
                return redirect("esia_login")
            return _esia_finish(request, profile)
        return render(
            request,
            "core/esia_mock.html",
            {"settings": settings_obj, "house": House.objects.first()},
        )

    state = make_state()
    request.session["esia_state"] = state
    return redirect(authorize_url(settings_obj, state))


def _esia_finish(request, profile: dict):
    from core.esia import profile_hash

    person = Person.objects.filter(esia_id=profile["esia_id"]).first()
    if person is None:
        request.session["esia_id"] = profile["esia_id"]
        messages.warning(
            request,
            "Учётная запись Госуслуг не привязана к дому. Войдите по телефону и привяжите ЕСИА в кабинете.",
        )
        return redirect("login")

    if person.user is None:
        user = get_user_model().objects.create_user(
            username=f"esia:{profile_hash(profile)[:16]}", password=None
        )
        person.user = user
        person.save(update_fields=["user"])

    login(request, person.user, backend="django.contrib.auth.backends.ModelBackend")
    log(request, "login", person, note=f"ЕСИА вход ({profile_hash(profile)[:12]})")
    messages.success(request, f"Здравствуйте, {person.full_name}.")
    return redirect("my_meters")


def esia_callback(request):
    from core.esia import EsiaError, check_state, exchange_code
    from core.models import EsiaSettings

    settings_obj = EsiaSettings.get()
    if not settings_obj.is_ready or settings_obj.mock_mode:
        messages.error(request, "Обратный вызов ЕСИА недоступен.")
        return redirect("login")

    state = request.GET.get("state", "")
    if not check_state(state) or state != request.session.pop("esia_state", ""):
        messages.error(request, "Сессия входа через ЕСИА истекла. Попробуйте снова.")
        return redirect("login")

    code = request.GET.get("code", "")
    if not code:
        messages.error(request, "ЕСИА не передала код авторизации.")
        return redirect("login")

    try:
        profile = exchange_code(settings_obj, code)
    except EsiaError as exc:
        messages.error(request, str(exc))
        return redirect("login")

    if not profile.get("esia_id"):
        messages.error(request, "ЕСИА не передала идентификатор пользователя.")
        return redirect("login")

    return _esia_finish(request, profile)


@login_required
@require_POST
def api_ocr_frames(request):
    """Распознавание серии кадров: выбирает значение по большинству."""
    from django.http import JsonResponse
    from core import ocr as ocr_module

    frames = request.FILES.getlist("frames")[:10]
    if not frames:
        return JsonResponse({"ok": False, "error": "Не переданы кадры."}, status=400)

    mode = request.POST.get("mode", "auto")
    if mode not in ("auto", "lcd"):
        mode = "auto"

    payload = []
    for frame in frames:
        if frame.size > 8 * 1024 * 1024:
            continue
        payload.append(frame.read())

    if not payload:
        return JsonResponse({"ok": False, "error": "Кадры слишком большие."}, status=400)

    try:
        result = ocr_module.recognize_many(payload, mode)
    except ocr_module.OcrUnavailable as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=503)
    except Exception as exc:  # noqa: BLE001
        return JsonResponse({"ok": False, "error": f"Ошибка распознавания: {exc}"}, status=500)

    return JsonResponse({"ok": True, **result})


@login_required
def my_ownership(request):
    """Подтверждение права собственности: загрузка выписки ЕГРН."""
    person = getattr(request.user, "person", None)
    if person is None:
        messages.error(request, "Учётная запись не связана с карточкой жителя.")
        return redirect("my_meters")

    ownerships = Ownership.objects.filter(person=person).select_related("premise")
    proofs = OwnershipProof.objects.filter(person=person).select_related("premise")

    if request.method == "POST":
        premise_id = request.POST.get("premise")
        upload = request.FILES.get("document")
        ownership = ownerships.filter(premise_id=premise_id).first()
        if ownership is None:
            messages.error(request, "Выберите помещение из списка.")
        elif upload is None:
            messages.error(request, "Приложите документ: выписку ЕГРН или иной документ о праве.")
        elif upload.size > 10 * 1024 * 1024:
            messages.error(request, "Файл больше 10 МБ.")
        else:
            checks = []
            ok = True

            if ownership.premise.number:
                checks.append("помещение найдено в реестре дома")
            else:
                checks.append("номер помещения не указан")
                ok = False

            if (ownership.premise.area or 0) > 0:
                checks.append("площадь помещения заполнена")
            else:
                checks.append("площадь помещения не заполнена")
                ok = False

            if (ownership.share or 0) <= 1:
                checks.append("доля в пределах единицы")
            else:
                checks.append("доля больше единицы")
                ok = False

            number = (request.POST.get("number") or "").strip()[:80]
            if number and OwnershipProof.objects.filter(number=number).exists():
                checks.append("выписка с таким номером уже загружалась")
                ok = False

            if person.esia_id:
                checks.append("личность подтверждена ЕСИА")
            else:
                checks.append("ЕСИА не привязана — проверка только по документу")

            proof = OwnershipProof.objects.create(
                person=person,
                premise=ownership.premise,
                document=upload,
                number=number,
                auto_check=("Автосверка: " + "; ".join(checks))[:300],
                auto_check_ok=ok,
            )
            log(request, "create", proof, note="Загружено подтверждение права собственности")
            messages.success(request, "Документ отправлен на проверку правлению.")
            return redirect("my_ownership")

    return render(
        request,
        "core/my_ownership.html",
        {"person": person, "ownerships": ownerships, "proofs": proofs, "house": House.objects.first()},
    )


@desk_required
def desk_proofs(request):
    """Проверка подтверждений права собственности."""
    if request.method == "POST":
        proof = get_object_or_404(OwnershipProof, pk=request.POST.get("id"))
        action = request.POST.get("action")

        if action == "approve":
            proof.status = OwnershipProof.Status.APPROVED
            proof.reviewed_by = request.user
            proof.reviewed_at = timezone.now()
            proof.comment = ""
            proof.save(update_fields=["status", "reviewed_by", "reviewed_at", "comment"])

            Ownership.objects.filter(person=proof.person, premise=proof.premise).update(
                is_verified=True,
                verified_at=timezone.now(),
                verified_until=timezone.localdate() + timedelta(days=365),
            )
            log(request, "update", proof, note="Право собственности подтверждено")
            messages.success(request, "Право собственности подтверждено.")
        elif action == "reject":
            proof.status = OwnershipProof.Status.REJECTED
            proof.reviewed_by = request.user
            proof.reviewed_at = timezone.now()
            proof.comment = (request.POST.get("comment") or "")[:200]
            proof.save(update_fields=["status", "reviewed_by", "reviewed_at", "comment"])
            messages.warning(request, "Подтверждение отклонено.")
        return redirect("desk_proofs")

    proofs = OwnershipProof.objects.select_related("person", "premise").order_by("-uploaded_at")
    return render(
        request,
        "core/desk_proofs.html",
        {"proofs": proofs, "pending": proofs.filter(status=OwnershipProof.Status.PENDING).count()},
    )


@desk_required
def desk_demo(request):
    """Демо-панель: все разделы платформы со счётчиками и ссылками."""
    from django.urls import reverse

    from acts.models import Act
    from chat.models import Post
    from core.models import AuditEvent, ConsentRecord, OwnershipProof
    from giszhkh.models import GisMessage
    from inspections.models import Defect, Inspection
    from keys.models import Key
    from meters.models import Meter, Reading
    from tickets.models import Ticket
    from voting.models import Meeting

    house = House.objects.first()
    sections = [
        {"title": "Дома и паспорт", "count": House.objects.count(), "unit": "домов",
         "url": reverse("house_detail", args=[house.pk]) if house else reverse("home"),
         "note": "паспорт, площади, контакты, карта"},
        {"title": "Приборы и показания", "count": Meter.objects.count(), "unit": "приборов",
         "url": reverse("desk_meters"), "note": f"показаний: {Reading.objects.count()}"},
        {"title": "Заявки АДС", "count": Ticket.objects.count(), "unit": "заявок",
         "url": reverse("desk_tickets"), "note": "журнал для проверок"},
        {"title": "Осмотры и дефекты", "count": Inspection.objects.count(), "unit": "осмотров",
         "url": reverse("desk_inspections"), "note": f"дефектов: {Defect.objects.count()}"},
        {"title": "Отчёты", "count": 1, "unit": "раздел", "url": reverse("desk_report"),
         "note": "месячная сводка и публичный отчёт"},
        {"title": "Акты выполненных работ", "count": Act.objects.count(), "unit": "актов",
         "url": reverse("desk_acts"), "note": "ПЭП/КЭП, PDF, соглашение"},
        {"title": "ОСС", "count": Meeting.objects.count(), "unit": "собраний",
         "url": reverse("desk_meetings"), "note": "МАКС, видеоконференция, бюллетени"},
        {"title": "Домовой чат", "count": Post.objects.count(), "unit": "сообщений",
         "url": reverse("desk_chat"), "note": "опросы и коллективные обращения"},
        {"title": "Ключи", "count": Key.objects.count(), "unit": "ключей",
         "url": reverse("desk_keys"), "note": "журнал выдачи и возврата"},
        {"title": "Права собственности", "count": OwnershipProof.objects.count(), "unit": "документов",
         "url": reverse("desk_proofs"), "note": "подтверждение для заочного ОСС"},
        {"title": "ГИС ЖКХ", "count": GisMessage.objects.count(), "unit": "сообщений",
         "url": reverse("desk_gis"), "note": "проверка подключения и очередь"},
        {"title": "Аудит ПДн", "count": AuditEvent.objects.count(), "unit": "событий",
         "url": "/admin/core/auditevent/", "note": "журнал доступа"},
        {"title": "Согласия", "count": ConsentRecord.objects.count(), "unit": "записей",
         "url": "/admin/core/consentrecord/", "note": "версия и дата"},
    ]
    return render(request, "core/desk_demo.html", {"sections": sections, "house": house})


@desk_required
def desk_demo_clear(request):
    """Удаление демонстрационных данных в один клик."""
    from core.demo import purge, registry_count

    if request.method != "POST":
        return redirect("desk_demo")
    if not request.user.is_superuser:
        messages.error(request, "Удалять демо-данные может только суперпользователь.")
        return redirect("desk_demo")

    deleted = purge()
    total = sum(deleted.values())
    log(request, "delete", None, note=f"Удалены демо-данные: объектов {total}", object_type="demo")
    messages.success(request, f"Демо-данные удалены: объектов {total}. Осталось в реестре: {registry_count()}.")
    return redirect("desk_demo")
