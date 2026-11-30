"""Импорт повесток и итогов ОСС из ГИС ЖКХ с контролем дублей."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from django.core.management.base import BaseCommand
from django.db import IntegrityError
from django.utils import timezone

from core.models import House
from voting.models import AgendaItem, Meeting


def dedup_key(house_id: int, title: str, opens_at, form: str) -> str:
    payload = "|".join([
        str(house_id),
        (title or "").strip().lower(),
        opens_at.strftime("%Y-%m-%d") if opens_at else "",
        form or "",
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


class Command(BaseCommand):
    help = "Импортирует повестки и итоги ОСС из ГИС ЖКХ без дублей"

    def add_arguments(self, parser):
        parser.add_argument("--file", default="", help="Путь к JSON-выгрузке ГИС ЖКХ")
        parser.add_argument("--url", default="", help="Адрес шлюза для запроса повесток")

    def handle(self, *args, **options):
        payload = self._load(options)
        if payload is None:
            return

        meetings = payload.get("meetings", payload if isinstance(payload, list) else [])
        house = House.objects.first()
        if not house:
            self.stderr.write("Нет дома в портале.")
            return

        created = updated = duplicates = 0

        for item in meetings:
            external_id = str(item.get("external_id") or item.get("id") or "").strip()
            title = (item.get("title") or "Собрание из ГИС ЖКХ")[:200]
            form = item.get("form", Meeting.Form.ABSENTEE)
            opens_at = _parse_dt(item.get("opens_at"))
            closes_at = _parse_dt(item.get("closes_at"))
            key = dedup_key(house.pk, title, opens_at, form)

            meeting = None
            if external_id:
                meeting = Meeting.objects.filter(external_id=external_id).first()
            if meeting is None:
                meeting = Meeting.objects.filter(dedup_key=key).first()
                if meeting is not None:
                    duplicates += 1
                    if external_id and not meeting.external_id:
                        meeting.external_id = external_id

            values = {
                "house": house,
                "title": title,
                "form": form,
                "status": item.get("status", Meeting.Status.OPEN),
                "source": Meeting.Source.GIS,
                "initiator": (item.get("initiator") or "")[:200],
                "opens_at": opens_at,
                "closes_at": closes_at,
                "imported_at": timezone.now(),
            }

            if meeting is None:
                try:
                    meeting = Meeting.objects.create(
                        external_id=external_id, dedup_key=key, **values
                    )
                    created += 1
                except IntegrityError:
                    meeting = Meeting.objects.get(dedup_key=key)
                    duplicates += 1
            else:
                for field, value in values.items():
                    setattr(meeting, field, value)
                meeting.save()
                updated += 1

            for index, question in enumerate(item.get("items", []), start=1):
                AgendaItem.objects.update_or_create(
                    meeting=meeting,
                    order=question.get("order", index),
                    defaults={
                        "title": (question.get("title") or "Вопрос")[:300],
                        "description": question.get("description", ""),
                    },
                )

            results = item.get("results")
            if results:
                meeting.external_results = results
                meeting.save(update_fields=["external_results"])

        self.stdout.write(self.style.SUCCESS(
            f"Создано: {created}, обновлено: {updated}, найдено дублей: {duplicates}"
        ))

    def _load(self, options):
        if options["file"]:
            with open(options["file"], "r", encoding="utf-8-sig") as handle:
                return json.load(handle)
        if options["url"]:
            import requests

            response = requests.get(options["url"], timeout=20)
            response.raise_for_status()
            return response.json()
        self.stderr.write("Укажите --file или --url.")
        return None


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed
