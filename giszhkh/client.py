"""Клиент SOAP-сервисов ГИС ЖКХ: проверка связи и выгрузка домов."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET

import requests
from django.utils import timezone

from .models import GisSettings


class GisError(Exception):
    """Ошибка обмена с ГИС ЖКХ."""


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

    cert, cert_error = _certificate(settings_obj)
    if cert_error:
        return False, cert_error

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


SOAP_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:ns="{namespace}">
  <soap:Body>
    <ns:{action}>
      <ns:orgPPAGUID>{org}</ns:orgPPAGUID>
    </ns:{action}>
  </soap:Body>
</soap:Envelope>"""

FIELD_ALIASES = {
    "guid": ("guid", "houseguid", "mkdguid", "id"),
    "address": ("address", "fulladdress", "addressstring"),
    "city": ("city", "settlement", "locality"),
    "floors": ("floors", "floorcount", "floorscount"),
    "entrances": ("entrances", "entrancecount"),
    "year": ("yearbuilt", "buildyear", "year"),
    "area": ("totalarea", "area"),
    "cadastral": ("cadastralnumber", "cadastral"),
}


def fetch_houses(settings_obj: GisSettings | None = None) -> list[dict]:
    """Выгрузить дома организации из ГИС ЖКХ."""
    houses, _ = fetch_payload(settings_obj)
    return houses


def fetch_payload(settings_obj: GisSettings | None = None) -> tuple[list[dict], str]:
    """Дома организации и её название (если пришло в ответе)."""
    settings_obj = settings_obj or GisSettings.get()

    if not settings_obj.is_configured:
        raise GisError("ГИС ЖКХ не настроена: проверьте включение, orgPPAGUID и адрес сервиса.")

    cert, cert_error = _certificate(settings_obj)
    if cert_error:
        raise GisError(cert_error)

    body = SOAP_TEMPLATE.format(
        namespace=settings_obj.soap_namespace,
        action=settings_obj.soap_action,
        org=settings_obj.org_guid,
    )

    try:
        response = requests.post(
            settings_obj.effective_endpoint,
            data=body.encode("utf-8"),
            timeout=settings_obj.timeout_seconds,
            cert=cert,
            verify=True,
            headers={
                "Content-Type": "application/soap+xml; charset=utf-8",
                "SOAPAction": settings_obj.soap_action,
            },
        )
    except requests.RequestException as exc:
        raise GisError(f"Нет связи с ГИС ЖКХ: {exc}") from exc

    if response.status_code != 200:
        raise GisError(f"ГИС ЖКХ вернул HTTP {response.status_code}.")

    houses = parse_houses(response.content)
    if not houses:
        raise GisError("Ответ получен, но домов в нём не найдено.")

    return houses, parse_organization(response.content)


ORG_FIELDS = {
    "name": ("shortname", "name", "fullname", "organizationname"),
    "phone": ("phone", "telephone", "workphone", "contactphone"),
    "email": ("email", "mail", "contactemail"),
    "address": ("address", "postaladdress", "legaladdress", "factaddress"),
}


def parse_organization(xml_bytes: bytes) -> dict:
    """Название и контакты организации из ответа ГИС ЖКХ."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return {}

    for element in root.iter():
        if _local(element.tag).lower() not in ("organization", "org", "organizationinfo"):
            continue

        fields = {_local(child.tag).lower(): (child.text or "").strip() for child in element}
        result = {}
        for key, aliases in ORG_FIELDS.items():
            for alias in aliases:
                if fields.get(alias):
                    result[key] = fields[alias][:160]
                    break

        if result:
            return result

    return {}


def parse_organization_name(xml_bytes: bytes) -> str:
    return parse_organization(xml_bytes).get("name", "")


def parse_houses(xml_bytes: bytes) -> list[dict]:
    """Разобрать ответ: элементы House с дочерними полями."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise GisError(f"Не удалось разобрать ответ: {exc}") from exc

    houses = []
    for element in root.iter():
        if _local(element.tag).lower() not in ("house", "mkd", "дом"):
            continue

        fields = {_local(child.tag).lower(): (child.text or "").strip() for child in element}
        if not fields:
            continue

        house = {}
        for key, aliases in FIELD_ALIASES.items():
            for alias in aliases:
                if fields.get(alias):
                    house[key] = fields[alias]
                    break

        if house.get("address"):
            houses.append(house)

    return houses


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _certificate(settings_obj: GisSettings) -> tuple[str | None, str | None]:
    if not settings_obj.certificate:
        return None, None
    path = settings_obj.certificate.path
    if not os.path.exists(path):
        return None, "Файл сертификата не найден на диске."
    return path, None


def diagnose(settings_obj: GisSettings | None = None) -> dict:
    """Расширенная проверка подключения с шагами и журналом обмена."""
    settings_obj = settings_obj or GisSettings.get()
    result = {
        "ok": False,
        "steps": [],
        "status": None,
        "duration_ms": 0,
        "error": "",
        "endpoint": settings_obj.effective_endpoint or "",
        "body": "",
    }

    def step(name: str, ok: bool, detail: str = "") -> None:
        result["steps"].append({"name": name, "ok": ok, "detail": detail})

    step("Интеграция включена", settings_obj.is_enabled)
    if not settings_obj.is_enabled:
        result["error"] = "Интеграция выключена в настройках."
        _save_check(settings_obj, result)
        return result

    step("Идентификатор организации (orgPPAGUID)", bool(settings_obj.org_guid), settings_obj.org_guid or "не заполнен")
    if not settings_obj.org_guid:
        result["error"] = "Не заполнен orgPPAGUID."
        _save_check(settings_obj, result)
        return result

    endpoint = result["endpoint"]
    step("Адрес SOAP-сервиса", bool(endpoint), endpoint or "не задан")
    if not endpoint:
        result["error"] = "Не задан адрес SOAP-сервиса."
        _save_check(settings_obj, result)
        return result

    cert, cert_error = _certificate(settings_obj)
    step("Сертификат УКЭП", cert_error is None, cert_error or "загружен")
    if cert_error:
        result["error"] = cert_error
        _save_check(settings_obj, result)
        return result

    if settings_obj.mock_mode:
        step("Демо-режим", True, "сетевые запросы не выполняются")
        result["ok"] = True
        result["message"] = "Демо-режим: настройки заполнены, сеть не проверялась."
        _save_check(settings_obj, result)
        return result

    from .integration_log import finish_exchange, log_exchange

    import time

    record, started = log_exchange(endpoint, "GET ?wsdl (проверка подключения)")
    try:
        response = requests.get(
            endpoint.rstrip("/") + "?wsdl",
            timeout=settings_obj.timeout_seconds,
            cert=cert,
            verify=True,
            headers={"Accept": "text/xml, application/xml"},
        )
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        result["status"] = response.status_code
        result["body"] = (response.text or "")[:600]
        step("Ответ сервиса", response.status_code == 200, f"HTTP {response.status_code}")
        result["ok"] = response.status_code == 200
        if not result["ok"]:
            result["error"] = f"Сервис вернул HTTP {response.status_code}."
        finish_exchange(record, started, status=response.status_code, body=response.text)
    except requests.RequestException as exc:
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        result["error"] = str(exc)[:300]
        step("Соединение", False, result["error"])
        finish_exchange(record, started, error=result["error"])

    _save_check(settings_obj, result)
    return result


def _save_check(settings_obj: GisSettings, result: dict) -> None:
    from django.utils import timezone

    if result["ok"]:
        message = f"Подключение работает, HTTP {result['status']}, {result['duration_ms']} мс."
    else:
        message = result["error"] or "Проверка не пройдена."
    settings_obj.last_check_at = timezone.now()
    settings_obj.last_check_ok = result["ok"]
    settings_obj.last_check_message = message[:300]
    settings_obj.save(update_fields=["last_check_at", "last_check_ok", "last_check_message"])
    result["message"] = message


def inspect_certificate(settings_obj: GisSettings | None = None) -> dict:
    """Разбор сертификата УКЭП: срок, издатель, отпечаток, цепочка."""
    from datetime import datetime, timezone as dt_timezone
    from pathlib import Path

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    settings_obj = settings_obj or GisSettings.get()
    result = {"ok": False, "message": "", "certificates": []}

    if not settings_obj.certificate:
        result["message"] = "Файл сертификата не загружен."
        return result

    try:
        raw = Path(settings_obj.certificate.path).read_bytes()
    except Exception as exc:  # noqa: BLE001
        result["message"] = f"Не удалось прочитать сертификат: {exc}"[:280]
        return result

    certs = []
    if b"-----BEGIN" in raw:
        import re

        for block in re.findall(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", raw, re.S):
            try:
                certs.append(x509.load_pem_x509_certificate(block))
            except Exception:
                continue
    else:
        try:
            certs.append(x509.load_der_x509_certificate(raw))
        except Exception as exc:  # noqa: BLE001
            result["message"] = f"Сертификат не читается: {exc}"[:280]
            return result

    if not certs:
        result["message"] = "В файле не найдено ни одного сертификата."
        return result

    now = datetime.now(dt_timezone.utc)
    chain_ok = True
    details = []

    for index, cert in enumerate(certs):
        expired = cert.not_valid_after_utc < now
        not_yet = cert.not_valid_before_utc > now
        fingerprint = cert.fingerprint(hashes.SHA256()).hex().upper()
        item = {
            "subject": cert.subject.rfc4514_string()[:200],
            "issuer": cert.issuer.rfc4514_string()[:200],
            "serial": format(cert.serial_number, "X")[:60],
            "valid_from": cert.not_valid_before_utc.strftime("%d.%m.%Y"),
            "valid_to": cert.not_valid_after_utc.strftime("%d.%m.%Y"),
            "fingerprint": fingerprint,
            "expired": expired,
            "role": "корневой/промежуточный" if index < len(certs) - 1 else "подписант",
        }
        details.append(item)
        if expired or not_yet:
            chain_ok = False

    # проверка подписи: каждый предыдущий выдан следующим
    for child, parent in zip(certs, certs[1:]):
        try:
            child.verify_directly_issued_by(parent)
        except Exception:
            chain_ok = False

    leaf = details[-1]
    if leaf["expired"]:
        result["message"] = f"Сертификат истёк {leaf['valid_to']}."
    elif not chain_ok:
        result["message"] = "Цепочка сертификатов не подтверждена."
    else:
        result["ok"] = True
        result["message"] = (
            f"Сертификат действителен до {leaf['valid_to']}, "
            f"отпечаток {leaf['fingerprint'][:16]}…"
        )

    result["certificates"] = details
    return result
