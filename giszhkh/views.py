from django.contrib import messages
from django.shortcuts import redirect, render

from core.models import House
from core.permissions import desk_required


@desk_required
def desk_gis(request):
    """Проверка подключения к ГИС ЖКХ с диагностикой."""
    from core.audit import log

    from .client import diagnose, inspect_certificate
    from .models import GisExchangeLog, GisSettings

    settings_obj = GisSettings.get()
    result = None

    if request.method == "POST":
        result = diagnose(settings_obj)
        log(request, "update", settings_obj, note="Проверка подключения ГИС ЖКХ")
        if result["ok"]:
            messages.success(request, result.get("message", "Подключение работает."))
        else:
            messages.error(request, result.get("message", "Проверка не пройдена."))

    cert_info = inspect_certificate(settings_obj)

    return render(
        request,
        "giszhkh/desk_gis.html",
        {
            "settings": settings_obj,
            "cert": cert_info,
            "result": result,
            "logs": GisExchangeLog.objects.all()[:10],
            "house": House.objects.first(),
        },
    )


@desk_required
def desk_gis_switch_environment(request):
    """Переключение профиля тест/прод одной кнопкой."""
    from .models import DEFAULT_ENDPOINTS, GisSettings

    if request.method != "POST":
        return redirect("desk_gis")

    settings_obj = GisSettings.get()
    current = settings_obj.environment
    new_env = "prod" if current == "test" else "test"
    settings_obj.environment = new_env

    default = DEFAULT_ENDPOINTS.get(new_env, "")
    if not settings_obj.endpoint_url or settings_obj.endpoint_url in DEFAULT_ENDPOINTS.values():
        settings_obj.endpoint_url = default
    settings_obj.save(update_fields=["environment", "endpoint_url"])

    label = "продакшн" if new_env == "prod" else "тестовый контур"
    messages.success(request, f"Профиль переключён на {label}.")
    return redirect("desk_gis")


@desk_required
def desk_gis_test_message(request):
    """Отправка пробного сообщения (тестовое показание) в шлюз."""
    from django.utils import timezone

    from .models import GisMessage, GisSettings
    from .outbox import send_now

    if request.method != "POST":
        return redirect("desk_gis")

    settings_obj = GisSettings.get()
    payload = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<MeterReading>\n"
        "  <Test>true</Test>\n"
        "  <MeterSerial>TEST-DIAG-001</MeterSerial>\n"
        f"  <Value>12345</Value>\n"
        f"  <SubmittedAt>{timezone.now().isoformat()}</SubmittedAt>\n"
        "</MeterReading>"
    )
    message = GisMessage.objects.create(
        kind=GisMessage.Kind.READING, object_id=0, payload=payload
    )
    sent = send_now(message)
    if sent:
        messages.success(request, "Тестовое показание отправлено, ответ смотрите в журнале ниже.")
    else:
        messages.warning(
            request,
            f"Тестовое сообщение не отправлено: {message.last_error or 'демо-режим или шлюз недоступен'}.",
        )
    return redirect("desk_gis")
