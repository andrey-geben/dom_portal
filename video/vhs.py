"""Клиент контура VHS: потоки и статус."""
from __future__ import annotations

import requests
from django.conf import settings

from .models import Camera


class VhsError(Exception):
    """VHS недоступен или не настроен."""


def _base() -> tuple[str, str]:
    base = (getattr(settings, "VHS_STREAMER_URL", "") or "").rstrip("/")
    key = getattr(settings, "VHS_API_KEY", "") or ""
    return base, key


def fetch_streams(timeout: float = 3.0) -> list[dict]:
    """Список потоков из VHS-Streamer: path, camera_id, camera_name, webrtc_url."""
    base, key = _base()
    if not base or not key:
        raise VhsError("Интеграция с VHS не настроена: задайте VHS_STREAMER_URL и VHS_API_KEY.")

    try:
        response = requests.get(
            f"{base}/api/integration/streams",
            headers={"X-VHS-Key": key, "Accept": "application/json"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise VhsError(f"VHS-Streamer недоступен: {exc}") from exc

    if response.status_code != 200:
        raise VhsError(f"VHS-Streamer вернул {response.status_code}.")

    payload = response.json()
    return payload.get("streams", [])


def security_url() -> str:
    return (getattr(settings, "VHS_SECURITY_URL", "") or "").rstrip("/")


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
