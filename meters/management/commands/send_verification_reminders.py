"""Команда рассылки напоминаний о поверке приборов."""
from django.core.management.base import BaseCommand

from meters.services import send_reminders


class Command(BaseCommand):
    help = "Находит приборы с истекающей или просроченной поверкой и рассылает напоминания"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="только показать, никому не писать")

    def handle(self, *args, **options):
        result = send_reminders(dry_run=options["dry_run"])
        prefix = "[dry-run] " if options["dry_run"] else ""

        for item in result["details"]:
            owner = item["owner"].full_name if item["owner"] else "собственник не найден"
            self.stdout.write(
                f"{prefix}{item['meter']} · кв. {item['meter'].premise.number} · "
                f"{item['label']} ({item['days']} дн.) · {owner}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}Отправлено: {result['sent']}, пропущено (уже отправляли): {result['skipped']}"
            )
        )
