"""Отправка уведомлений жителям через MAX Bot API."""
from __future__ import annotations

import requests
from django.conf import settings

from .models import MaxMessage, Person, PortalSettings


API_BASE = "https://platform-api2.max.ru/messages"


def send_message(person: Person, text: str) -> MaxMessage:
    """Отправить сообщение жителю. В демо-режиме только журналируется."""
    portal = PortalSettings.get()
    record = MaxMessage.objects.create(
        person=person, user_id=person.max_user_id, text=text
    )

    if not portal.max_bot_enabled or not person.max_user_id:
        record.status = MaxMessage.Status.ERROR
        record.error = "МАКС выключен или у жителя не указан user_id"
        record.save(update_fields=["status", "error"])
        return record

    if portal.max_mock_mode:
        record.status = MaxMessage.Status.SENT
        record.save(update_fields=["status"])
        return record

    try:
        response = requests.post(
            API_BASE,
            params={"access_token": portal.max_bot_token, "user_id": person.max_user_id},
            json={"text": text},
            timeout=10,
        )
        if response.ok:
            record.status = MaxMessage.Status.SENT
        else:
            record.status = MaxMessage.Status.ERROR
            record.error = f"HTTP {response.status_code}: {response.text[:200]}"
    except requests.RequestException as exc:
        record.status = MaxMessage.Status.ERROR
        record.error = str(exc)[:300]

    record.save(update_fields=["status", "error"])
    return record


def meeting_invite_text(meeting) -> str:
    def _dt(value):
        return value.strftime("%d.%m.%Y %H:%M") if value else "по регламенту"

    lines = [
        f"Собрание собственников: {meeting.title}",
        f"Голосование: {_dt(meeting.opens_at)} — {_dt(meeting.closes_at)}",
        f"Вопросов в повестке: {meeting.items.count()}",
    ]
    if meeting.video_url:
        lines.append(f"Видеоконференция: {meeting.video_url}")
    if meeting.video_code:
        lines.append(f"Код участия: {meeting.video_code}")
    lines.append("Голосование и бюллетени: кабинет портала, раздел «ОСС».")
    return "\n".join(lines)
