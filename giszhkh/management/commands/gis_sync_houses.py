"""Синхронизация домов из ГИС ЖКХ."""
from django.core.management.base import BaseCommand

from giszhkh.sync import sync_houses


class Command(BaseCommand):
    help = "Загружает дома организации из ГИС ЖКХ и ставит их на карту по адресам"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Выполнить синхронизацию, даже если интервал ещё не истёк",
        )

    def handle(self, *args, **options):
        message = sync_houses(force=options["force"])
        self.stdout.write(self.style.SUCCESS(message))
