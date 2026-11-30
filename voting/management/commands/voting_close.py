"""Автоматическое завершение голосований по дедлайну."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from voting.models import Meeting


class Command(BaseCommand):
    help = "Закрывает голосования с истёкшим сроком и формирует номер протокола"

    def handle(self, *args, **options):
        now = timezone.now()
        closed = 0
        for meeting in Meeting.objects.filter(status=Meeting.Status.OPEN, closes_at__lt=now):
            meeting.status = Meeting.Status.CLOSED
            meeting.protocol_date = timezone.localdate()
            if not meeting.protocol_number:
                meeting.protocol_number = f"{meeting.pk}/ОСС-{meeting.protocol_date:%Y}"
            meeting.save(update_fields=["status", "protocol_date", "protocol_number"])
            closed += 1
            self.stdout.write(f"Закрыто: {meeting.title}")

        self.stdout.write(self.style.SUCCESS(f"Завершено собраний: {closed}"))
