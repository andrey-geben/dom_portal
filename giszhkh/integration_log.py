"""Журналирование обмена с ГИС ЖКХ."""
from __future__ import annotations

import time

from django.utils import timezone

from .models import GisExchangeLog

MAX_BODY = 6000


def log_exchange(endpoint: str, request_body: str, *, message=None) -> tuple[GisExchangeLog, float]:
    """Начать запись обмена: возвращает запись и время старта."""
    record = GisExchangeLog.objects.create(
        message=message,
        endpoint=(endpoint or "")[:300],
        request_body=(request_body or "")[:MAX_BODY],
    )
    return record, time.monotonic()


def finish_exchange(
    record: GisExchangeLog,
    started: float,
    *,
    status: int | None = None,
    body: str = "",
    error: str = "",
) -> GisExchangeLog:
    record.response_status = status
    record.response_body = (body or "")[:MAX_BODY]
    record.error = (error or "")[:300]
    record.duration_ms = int((time.monotonic() - started) * 1000)
    record.ok = bool(status and 200 <= status < 300)
    record.save()
    return record
