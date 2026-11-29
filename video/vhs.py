"""Клиент контура VHS: потоки и статус."""
from __future__ import annotations

import time
from urllib.parse import urlsplit, urlunsplit

import requests
from django.conf import settings
from django.db.models import Q

from .models import Camera


class VhsError(Exception):
    """VHS недоступен или не настроен."""


_security_cache: tuple[float, bool] | None = None
SECURITY_CACHE_SECONDS = 30


def _config(house=None) -> tuple[str, str, str, str]:
    """Настройки VHS: приоритет — подключение дома, иначе глобальные."""
    if house is not None:
        connection = getattr(house, "vhs", None)
        if connection is not None and connection.is_ready:
            return (
                connection.streamer_url.rstrip("/"),
                connection.api_key,
                connection.security_url.rstrip("/"),
                connection.sso_secret,
            )

    return (
        (getattr(settings, "VHS_STREAMER_URL", "") or "").rstrip("/"),
        getattr(settings, "VHS_API_KEY", "") or "",
        (getattr(settings, "VHS_SECURITY_URL", "") or "").rstrip("/"),
        getattr(settings, "VHS_SSO_SECRET", "") or "",
    )


def _base(house=None) -> tuple[str, str]:
    base, key, _, _ = _config(house)
    return base, key


def _connection(house=None):
    """Настройки контура дома, если подключение включено."""
    if house is None:
        return None
    connection = getattr(house, "vhs", None)
    if connection is not None and connection.is_enabled:
        return connection
    return None


def _public_url(url: str, public_base: str) -> str:
    """Переписать адрес потока на публичный хост автономного сервера."""
    if not public_base:
        return url

    source = urlsplit(url)
    target = urlsplit(public_base)

    userinfo = ""
    if source.username:
        userinfo = source.username
        if source.password:
            userinfo += ":" + source.password
        userinfo += "@"

    netloc = userinfo + target.netloc
    return urlunsplit((target.scheme or source.scheme, netloc, source.path, source.query, ""))


def fetch_streams(timeout: float | None = None, house=None) -> list[dict]:
    """Список потоков из VHS-Streamer: path, camera_id, camera_name, webrtc_url."""
    base, key = _base(house)
    if not base or not key:
        raise VhsError("Интеграция с VHS не настроена: задайте VHS_STREAMER_URL и VHS_API_KEY.")

    connection = _connection(house)
    verify = connection.verify_ssl if connection else True
    if timeout is None:
        timeout = connection.timeout_seconds if connection else 3

    try:
        response = requests.get(
            f"{base}/api/integration/streams",
            headers={"X-VHS-Key": key, "Accept": "application/json"},
            timeout=timeout,
            verify=verify,
        )
    except requests.RequestException as exc:
        raise VhsError(f"VHS-Streamer недоступен: {exc}") from exc

    if response.status_code != 200:
        raise VhsError(f"VHS-Streamer вернул {response.status_code}.")

    payload = response.json()
    streams = payload.get("streams", [])

    if connection and connection.public_stream_base:
        for stream in streams:
            if stream.get("webrtc_url"):
                stream["webrtc_url"] = _public_url(
                    stream["webrtc_url"], connection.public_stream_base
                )

    return streams


def security_url(house=None) -> str:
    return _config(house)[2]


def security_available(timeout: float = 1.5, house=None) -> bool:
    """Подключён ли модуль VHS-Security. Без него портал работает как обычно."""
    global _security_cache

    url = security_url(house)
    if not url:
        return False

    now = time.monotonic()
    if _security_cache and now - _security_cache[0] < SECURITY_CACHE_SECONDS:
        return _security_cache[1]

    try:
        connection = _connection(house)
        response = requests.get(
            f"{url}/api/integration/info",
            timeout=timeout,
            verify=connection.verify_ssl if connection else True,
        )
        ready = response.ok and (response.json() or {}).get("app") == "VHS-Security"
    except (requests.RequestException, ValueError):
        ready = False

    _security_cache = (now, ready)
    return ready


def cameras_for(user) -> "QuerySet[Camera]":
    """Камеры, доступные пользователю: сотруднику — все, жителю — свой этаж, 1-й и парковка."""
    cameras = Camera.objects.filter(is_active=True)

    if getattr(user, "is_staff", False):
        return cameras.order_by("sort_order", "name")

    person = getattr(user, "person", None)
    if person is None:
        return cameras.none()

    floors = set(
        person.ownerships.values_list("premise__floor", flat=True)
    )
    floors.discard(None)
    floors.add(1)

    return cameras.filter(Q(floor__in=floors) | Q(place=Camera.Place.PARKING)).order_by(
        "sort_order", "name"
    )


def import_streams(streams: list[dict]) -> int:
    """Создать камеры по потокам VHS. Возвращает число новых записей."""
    created = 0
    for index, stream in enumerate(streams):
        path = (stream.get("path") or "").strip()
        if not path:
            continue
        _, was_created = Camera.objects.get_or_create(
            stream_path=path,
            defaults={
                "name": stream.get("camera_name") or path,
                "vhs_camera_id": str(stream.get("camera_id") or ""),
                "sort_order": index,
            },
        )
        created += int(was_created)
    return created
