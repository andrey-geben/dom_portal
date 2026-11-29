"""Геокодирование адресов через Яндекс.Геокодер."""
from __future__ import annotations

import requests

from core.models import PortalSettings


class GeocodeError(Exception):
    """Адрес не найден или сервис недоступен."""


YANDEX_GEOCODER_URL = "https://geocode-maps.yandex.ru/1.x/"


def geocode(address: str, city: str = "") -> dict:
    """Найти координаты и уточнения по адресу через Яндекс.Геокодер."""
    query = ", ".join(part for part in (city.strip(), address.strip()) if part)
    if not query:
        raise GeocodeError("Укажите адрес.")

    api_key = (PortalSettings.get().yandex_maps_api_key or "").strip()
    if not api_key:
        raise GeocodeError(
            "Не задан API-ключ Яндекс.Карт. Добавьте его в админке: Настройки портала → Карта."
        )

    try:
        response = requests.get(
            YANDEX_GEOCODER_URL,
            params={
                "apikey": api_key,
                "geocode": query,
                "format": "json",
                "results": 1,
                "lang": "ru_RU",
            },
            timeout=8,
        )
    except requests.RequestException as exc:
        raise GeocodeError(f"Сервис карт недоступен: {exc}") from exc

    if response.status_code != 200:
        raise GeocodeError(f"Сервис карт вернул {response.status_code}.")

    try:
        members = (
            response.json()
            .get("response", {})
            .get("GeoObjectCollection", {})
            .get("featureMember", [])
        )
    except ValueError as exc:
        raise GeocodeError("Не удалось разобрать ответ сервиса карт.") from exc

    if not members:
        raise GeocodeError("Адрес не найден. Уточните улицу и номер дома.")

    geo_object = members[0].get("GeoObject", {})
    pos = (
        geo_object.get("Point", {}).get("pos", "")
    )
    if not pos:
        raise GeocodeError("Адрес не найден. Уточните улицу и номер дома.")

    lon_str, lat_str = pos.split(" ")
    meta = geo_object.get("metaDataProperty", {}).get("GeocoderMetaData", {})
    address_details = meta.get("Address", {})
    components = {
        item.get("kind"): item.get("name")
        for item in address_details.get("Components", [])
    }

    return {
        "lat": float(lat_str),
        "lon": float(lon_str),
        "display_name": meta.get("text") or geo_object.get("name") or query,
        "city": components.get("locality") or components.get("province") or city,
        "postcode": address_details.get("postal_code", ""),
        "house_number": components.get("house", ""),
        "road": components.get("street", ""),
    }
