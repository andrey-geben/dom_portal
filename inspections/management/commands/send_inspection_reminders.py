"""Команда напоминаний о ближайших осмотрах."""
from django.core.management.base import BaseCommand

from inspections.services import send_inspection_reminders


class Command(BaseCommand):
    help = "Напоминает сотрудникам об осмотрах в ближайшие 30 дней и просроченных"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30, help="горизонт в днях")

    def handle(self, *args, **options):
        result = send_inspection_reminders(days=options["days"])
        self.stdout.write(
            self.style.SUCCESS(f"Отправлено: {result['sent']}, пропущено (уже напоминали): {result['skipped']}")
        )
