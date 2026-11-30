"""Тестовая квартира с полным набором приборов — только для администратора."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.models import House, Ownership, Person, Premise
from meters.models import Meter


class Command(BaseCommand):
    help = "Создаёт тестовую квартиру с приборами ХВС, ГВС и электроэнергии для проверки распознавания"

    def handle(self, *args, **options):
        house = House.objects.first()
        if house is None:
            self.stderr.write("Нет дома — сначала выполните seed_demo.")
            return

        admin = (
            get_user_model().objects.filter(is_superuser=True, username="admin").first()
            or get_user_model().objects.filter(is_superuser=True).order_by("id").first()
        )
        if admin is None:
            self.stderr.write("Нет суперпользователя — сначала создайте администратора.")
            return

        premise, _ = Premise.objects.get_or_create(
            house=house,
            number="ТЕСТ",
            defaults=dict(kind=Premise.Kind.APARTMENT, floor=1, area=40),
        )

        person, _ = Person.objects.get_or_create(
            full_name="Тестовый стенд (админ)",
            defaults=dict(phone="", is_active=True),
        )
        person.user = admin
        person.is_active = True
        person.save(update_fields=["user", "is_active"])

        Ownership.objects.get_or_create(
            premise=premise, person=person, defaults=dict(is_owner=True)
        )

        test_meters = [
            ("TEST-HVS-001", Meter.Kind.COLD_WATER, "Кухня, ХВС", 72, False),
            ("TEST-GVS-001", Meter.Kind.HOT_WATER, "Кухня, ГВС", 72, False),
            ("TEST-EL-001", Meter.Kind.ELECTRICITY, "Щиток в прихожей", 48, True),
        ]

        created = 0
        for serial, kind, location, mpi, two_tariff in test_meters:
            _, was_created = Meter.objects.update_or_create(
                serial=serial,
                defaults=dict(
                    premise=premise,
                    kind=kind,
                    model_name="Тестовый стенд",
                    location=location,
                    mpi_months=mpi,
                    is_two_tariff=two_tariff,
                    review_status=Meter.Review.APPROVED,
                    status=Meter.Status.ACTIVE,
                ),
            )
            created += int(was_created)

        self.stdout.write(self.style.SUCCESS(
            f"Тестовая квартира «{premise.number}» готова. Приборов: {Meter.objects.filter(premise=premise).count()}, "
            f"создано: {created}. Доступ: {admin.username}."
        ))
