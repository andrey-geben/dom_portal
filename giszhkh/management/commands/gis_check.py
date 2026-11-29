"""Проверка подключения к ГИС ЖКХ."""
from django.core.management.base import BaseCommand

from giszhkh.client import probe


class Command(BaseCommand):
    help = "Проверяет доступность SOAP-сервиса ГИС ЖКХ и сохраняет результат"

    def handle(self, *args, **options):
        ok, message = probe()
        style = self.style.SUCCESS if ok else self.style.ERROR
        self.stdout.write(style(("OK: " if ok else "ОШИБКА: ") + message))
