"""Проверка сроков подписания актов и авто-оформление."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from acts.models import Act


class Command(BaseCommand):
    help = "Акты на подписании с истёкшим сроком переводятся в статус «оформлен»"

    def handle(self, *args, **options):
        overdue = Act.objects.filter(
            status=Act.Status.SIGNING, deadline__lt=timezone.localdate()
        )
        changed = 0
        for act in overdue:
            if act.expire_if_due():
                changed += 1
                self.stdout.write(f"Акт № {act.number} — оформлен по истечении срока")

        self.stdout.write(self.style.SUCCESS(f"Обработано актов: {changed}"))
