"""Выгрузка ОСС, созданных в портале, в ГИС ЖКХ."""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from giszhkh.models import GisMessage, GisSettings
from giszhkh.outbox import enqueue_meeting
from voting.models import Meeting


class Command(BaseCommand):
    help = "Ставит в очередь ГИС ЖКХ собрания, созданные в портале (с контролем повторной выгрузки)"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--retry-errors", action="store_true")

    def handle(self, *args, **options):
        settings_obj = GisSettings.get()
        if not settings_obj.is_enabled:
            self.stdout.write(self.style.WARNING("ГИС ЖКХ выключена в настройках."))
            return

        statuses = [Meeting.export_status.field.default, "error"]
        if not options["retry_errors"]:
            statuses = ["pending"]

        meetings = Meeting.objects.filter(
            source=Meeting.Source.PORTAL,
            export_status__in=statuses,
        ).exclude(status=Meeting.Status.DRAFT)[: options["limit"]]

        sent = 0
        for meeting in meetings:
            message = enqueue_meeting(meeting)
            meeting.exported_at = timezone.now()
            meeting.export_status = "sent" if settings_obj.mock_mode else "pending"
            meeting.save(update_fields=["exported_at", "export_status"])
            sent += 1
            self.stdout.write(f"ОСС {meeting.pk}: сообщение {message.pk}")

        self.stdout.write(self.style.SUCCESS(f"Выгружено собраний: {sent}"))
