"""Импорт собраний ОСС из ГИС ЖКХ."""
from __future__ import annotations

import json
from datetime import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import House
from voting.models import AgendaItem, Meeting


class Command(BaseCommand):
    help = "Импортирует повестки ОСС из ГИС ЖКХ (файл JSON или настроенный шлюз)"

    def add_arguments(self, parser):
        parser.add_argument("--file", default="", help="Путь к JSON-выгрузке ГИС ЖКХ")
        parser.add_argument("--url", default="", help="Адрес шлюза для запроса повесток")

    def handle(self, *args, **options):
        payload = None
        if options["file"]:
            with open(options["file"], "r", encoding="utf-8-sig") as handle:
                payload = json.load(handle)
        elif options["url"]:
            import requests

            response = requests.get(options["url"], timeout=20)
            response.raise_for_status()
            payload = response.json()
        else:
            self.stderr.write("Укажите --file или --url.")
            return

        meetings = payload.get("meetings", payload if isinstance(payload, list) else [])
        created = updated = 0

        for item in meetings:
            external_id = str(item.get("external_id") or item.get("id") or "").strip()
            if not external_id:
                continue

            house = House.objects.first()
            if not house:
                self.stderr.write("Нет дома в портале.")
                return

            meeting, is_new = Meeting.objects.update_or_create(
                external_id=external_id,
                defaults={
                    "house": house,
                    "title": item.get("title", "Собрание из ГИС ЖКХ")[:200],
                    "form": item.get("form", Meeting.Form.ABSENTEE),
                    "status": item.get("status", Meeting.Status.OPEN),
                    "source": Meeting.Source.GIS,
                    "initiator": item.get("initiator", "")[:200],
                    "opens_at": _parse_dt(item.get("opens_at")),
                    "closes_at": _parse_dt(item.get("closes_at")),
                    "imported_at": timezone.now(),
                },
            )
            if is_new:
                created += 1
            else:
                updated += 1

            for index, question in enumerate(item.get("items", []), start=1):
                AgendaItem.objects.update_or_create(
                    meeting=meeting,
                    order=question.get("order", index),
                    defaults={
                        "title": question.get("title", "Вопрос")[:300],
                        "description": question.get("description", ""),
                    },
                )

        self.stdout.write(self.style.SUCCESS(f"Создано: {created}, обновлено: {updated}"))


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
