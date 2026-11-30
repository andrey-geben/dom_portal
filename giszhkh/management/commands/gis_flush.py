"""Отправка очереди сообщений в ГИС ЖКХ."""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from giszhkh.models import GisMessage, GisSettings


class Command(BaseCommand):
    help = "Отправляет накопленные сообщения в ГИС ЖКХ (в демо-режиме помечает отправленными)"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--retry-errors", action="store_true")

    def handle(self, *args, **options):
        settings_obj = GisSettings.get()
        if not settings_obj.is_enabled:
            self.stdout.write(self.style.WARNING("ГИС ЖКХ выключена в настройках."))
            return

        query = GisMessage.objects.filter(status=GisMessage.Status.PENDING)
        if options["retry_errors"]:
            query = GisMessage.objects.filter(status__in=[GisMessage.Status.PENDING, GisMessage.Status.ERROR])

        sent = 0
        failed = 0

        for message in query.order_by("created_at")[: options["limit"]]:
            message.attempts += 1

            if settings_obj.mock_mode:
                message.status = GisMessage.Status.SENT
                message.sent_at = timezone.now()
                message.last_error = ""
                message.save()
                sent += 1
                continue

            try:
                import requests

                response = requests.post(
                    settings_obj.endpoint_url,
                    data=message.payload.encode("utf-8"),
                    headers={"Content-Type": "application/xml", "SOAPAction": settings_obj.soap_action},
                    timeout=settings_obj.timeout,
                )
                if response.ok:
                    message.status = GisMessage.Status.SENT
                    message.sent_at = timezone.now()
                    message.last_error = ""
                    sent += 1
                else:
                    message.status = GisMessage.Status.ERROR
                    message.last_error = f"HTTP {response.status_code}"[:300]
                    failed += 1
            except Exception as exc:  # noqa: BLE001
                message.status = GisMessage.Status.ERROR
                message.last_error = str(exc)[:300]
                failed += 1

            message.save()

        self.stdout.write(self.style.SUCCESS(f"Отправлено: {sent}, ошибок: {failed}"))
