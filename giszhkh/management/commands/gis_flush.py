"""Отправка очереди сообщений в ГИС ЖКХ."""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from giszhkh.models import GisMessage, GisSettings
from giszhkh.outbox import send_now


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
            query = GisMessage.objects.filter(
                status__in=[GisMessage.Status.PENDING, GisMessage.Status.ERROR]
            )

        sent = 0
        failed = 0

        for message in query.order_by("created_at")[: options["limit"]]:
            if settings_obj.mock_mode:
                message.attempts += 1
                message.status = GisMessage.Status.SENT
                message.sent_at = timezone.now()
                message.last_error = ""
                message.save()
                sent += 1
                continue

            if send_now(message):
                sent += 1
            else:
                failed += 1

        self.stdout.write(self.style.SUCCESS(f"Отправлено: {sent}, ошибок: {failed}"))
