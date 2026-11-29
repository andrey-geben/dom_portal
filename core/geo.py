"""Геокодирование адресов через OpenStreetMap (Nominatim)."""
from __future__ import annotations

import requests


class GeocodeError(Exception):
    """Адрес не найден или сервис недоступен."""


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "DomPortal/1.0 (TSZH Sadovaya 52)"


def geocode(address: str, city: str = "") -> dict:
    """Найти координаты и уточнения по адресу."""
    query = ", ".join(part for part in (city.strip(), address.strip()) if part)
    if not query:
        raise GeocodeError("Укажите адрес.")

    try:
        response = requests.get(
            NOMINATIM_URL,
            params={"q": query, "format": "json", "limit": 1, "addressdetails": 1},
            headers={"User-Agent": USER_AGENT, "Accept-Language": "ru"},
            timeout=8,
        )
    except requests.RequestException as exc:
        raise GeocodeError(f"Сервис карт недоступен: {exc}") from exc

    if response.status_code != 200:
        raise GeocodeError(f"Сервис карт вернул {response.status_code}.")

    results = response.json()
    if not results:
        raise GeocodeError("Адрес не найден. Уточните улицу и номер дома.")

    item = results[0]
    details = item.get("address", {})
    return {
        "lat": float(item["lat"]),
        "lon": float(item["lon"]),
        "display_name": item.get("display_name", query),
        "city": details.get("city") or details.get("town") or details.get("village") or city,
        "postcode": details.get("postcode", ""),
        "house_number": details.get("house_number", ""),
        "road": details.get("road") or details.get("pedestrian") or "",
    }
