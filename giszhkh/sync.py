"""Синхронизация домов из ГИС ЖКХ."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.utils import timezone

from core.geo import GeocodeError, geocode
from core.models import House

from .client import GisError, fetch_payload
from .models import GisSettings


def sync_houses(force: bool = False) -> str:
    """Подтянуть дома организации и поставить их на карту. Возвращает отчёт."""
    settings_obj = GisSettings.get()

    if not settings_obj.is_configured:
        return "ГИС ЖКХ не настроена: включите интеграцию, укажите orgPPAGUID и адрес сервиса."
    if not force and not settings_obj.auto_sync:
        return "Автосинхронизация выключена в настройках."
    if not force and not settings_obj.sync_due:
        return (
            f"Синхронизация не требуется: последняя была {settings_obj.last_sync_at:%d.%m.%Y}, "
            f"интервал {settings_obj.sync_interval_days} дн."
        )

    try:
        items, organization = fetch_payload(settings_obj)
    except GisError as exc:
        _record(settings_obj, ok=False, message=str(exc), count=0)
        return f"Ошибка синхронизации: {exc}"

    if organization:
        _apply_organization(organization)

    created = updated = placed = geo_failed = 0

    for item in items:
        address = (item.get("address") or "").strip()
        if not address:
            continue

        guid = (item.get("guid") or "").strip()
        house = House.objects.filter(gis_guid=guid).first() if guid else None
        is_new = house is None
        if is_new:
            house = House(address=address, gis_guid=guid)

        house.address = address
        house.city = (item.get("city") or house.city or "Нижний Тагил")[:80]
        house.floors = _to_int(item.get("floors"), house.floors or 1)
        house.entrances = _to_int(item.get("entrances"), house.entrances or 1)
        house.year_built = _to_int(item.get("year"), house.year_built)
        house.total_area = _to_decimal(item.get("area")) or house.total_area
        house.cadastral_number = (item.get("cadastral") or house.cadastral_number or "")[:40]
        house.data_source = House.Source.GIS

        if not house.has_coords:
            try:
                found = geocode(address, house.city)
            except GeocodeError:
                geo_failed += 1
            else:
                house.latitude = Decimal(str(round(found["lat"], 6)))
                house.longitude = Decimal(str(round(found["lon"], 6)))
                placed += 1

        house.save()
        created += int(is_new)
        updated += int(not is_new)

    message = (
        f"Домов получено: {len(items)}. Новых: {created}, обновлено: {updated}, "
        f"поставлено на карту: {placed}"
        + (f", без координат: {geo_failed}" if geo_failed else "")
        + "."
    )
    _record(settings_obj, ok=True, message=message, count=len(items))
    return message


def _apply_organization(organization: dict) -> None:
    """Контакты из ГИС ЖКХ — только в пустые поля настроек портала."""
    from core.models import PortalSettings

    portal = PortalSettings.get()
    mapping = {
        "company_name": organization.get("name", ""),
        "company_phone": organization.get("phone", ""),
        "company_email": organization.get("email", ""),
        "company_address": organization.get("address", ""),
    }

    changed = []
    for field, value in mapping.items():
        if value and not (getattr(portal, field) or "").strip():
            setattr(portal, field, value[:160])
            changed.append(field)

    if changed:
        portal.save(update_fields=changed)


def _record(settings_obj: GisSettings, ok: bool, message: str, count: int) -> None:
    settings_obj.last_sync_at = timezone.now()
    settings_obj.last_sync_ok = ok
    settings_obj.last_sync_message = message[:300]
    settings_obj.synced_houses = count
    settings_obj.save(
        update_fields=["last_sync_at", "last_sync_ok", "last_sync_message", "synced_houses"]
    )


def _to_int(value, default=None):
    if value in (None, ""):
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", ".").strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
