"""Проверка доступности SOAP-сервисов ГИС ЖКХ."""
from __future__ import annotations

import os

import requests
from django.utils import timezone

from .models import GisSettings


def probe(settings_obj: GisSettings | None = None, save: bool = True) -> tuple[bool, str]:
    """Лёгкая проверка: доступен ли WSDL по адресу сервиса."""
    settings_obj = settings_obj or GisSettings.get()

    ok, message = _check(settings_obj)

    if save:
        settings_obj.last_check_at = timezone.now()
        settings_obj.last_check_ok = ok
        settings_obj.last_check_message = message[:300]
        settings_obj.save(update_fields=["last_check_at", "last_check_ok", "last_check_message"])

    return ok, message


def _check(settings_obj: GisSettings) -> tuple[bool, str]:
    if not settings_obj.is_enabled:
        return False, "Интеграция выключена — включите её в настройках."
    if not settings_obj.org_guid:
        return False, "Не заполнен идентификатор организации (orgPPAGUID)."

    endpoint = settings_obj.effective_endpoint
    if not endpoint:
        return False, "Не задан адрес SOAP-сервиса."

    cert = None
    if settings_obj.certificate:
        cert = settings_obj.certificate.path
        if not os.path.exists(cert):
            return False, "Файл сертификата не найден на диске."

    try:
        response = requests.get(
            endpoint.rstrip("/") + "?wsdl",
            timeout=settings_obj.timeout_seconds,
            cert=cert,
            verify=True,
            headers={"Accept": "text/xml, application/xml"},
        )
    except requests.RequestException as exc:
        return False, f"Нет связи с сервисом: {exc}"[:290]

    if response.status_code == 200:
        return True, "Сервис отвечает, WSDL доступен."

    return False, f"Сервис вернул HTTP {response.status_code}."[:290]
