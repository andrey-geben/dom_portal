from datetime import date
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from core.models import House, Ownership, Person, Premise
from meters.models import Meter, Reading, VerificationNotice
from meters.services import classify, send_reminders


def make_meter(house, number, verified_on, serial):
    premise = Premise.objects.create(house=house, number=str(number), area=40)
    return Meter.objects.create(
        premise=premise,
        kind=Meter.Kind.COLD_WATER,
        serial=serial,
        verified_on=verified_on,
        mpi_months=72,
    )


class MeterTests(TestCase):
    def setUp(self):
        house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=house, number="1", area=40)

    def test_next_verification(self):
        meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="HVS-1",
            verified_on=date(2024, 3, 15),
            mpi_months=72,
        )
        self.assertEqual(meter.next_verification, date(2030, 3, 15))
        self.assertEqual(meter.verification_state, "ok")

    def test_reading_unique_per_period(self):
        meter = Meter.objects.create(premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-2")
        period = date(2026, 11, 1)
        Reading.objects.create(meter=meter, period=period, value=10)
        with self.assertRaises(Exception):
            Reading.objects.create(meter=meter, period=period, value=11)


class VerificationClassifyTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.today = date(2026, 11, 29)

    def test_expired(self):
        meter = make_meter(self.house, 1, date(2020, 6, 1), "HVS-E")
        self.assertEqual(classify(meter, self.today), VerificationNotice.Kind.EXPIRED)

    def test_due_30(self):
        meter = make_meter(self.house, 2, date(2020, 12, 20), "HVS-30")
        self.assertEqual(classify(meter, self.today), VerificationNotice.Kind.DUE_30)

    def test_due_60(self):
        meter = make_meter(self.house, 3, date(2021, 1, 20), "HVS-60")
        self.assertEqual(classify(meter, self.today), VerificationNotice.Kind.DUE_60)

    def test_far_away(self):
        meter = make_meter(self.house, 4, date(2024, 5, 1), "HVS-OK")
        self.assertIsNone(classify(meter, self.today))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReminderTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000003")
        self.person = Person.objects.create(
            full_name="Сидоров С. С.", phone="+7 900 000-00-03", email="sidorov@example.ru", user=self.user
        )
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="HVS-0001",
            verified_on=date(2020, 6, 1),
            mpi_months=72,
        )

    def test_reminder_sent_once(self):
        result = send_reminders(today=date(2026, 11, 29))

        self.assertEqual(result["sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("sidorov@example.ru", mail.outbox[0].to)

        again = send_reminders(today=date(2026, 11, 29))
        self.assertEqual(again["sent"], 0)
        self.assertEqual(again["skipped"], 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_dry_run_does_not_create_notices(self):
        result = send_reminders(today=date(2026, 11, 29), dry_run=True)

        self.assertEqual(result["sent"], 1)
        self.assertEqual(VerificationNotice.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)


class VerificationPageTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="HVS-0001",
            verified_on=date(2020, 6, 1),
            mpi_months=72,
        )
        self.staff = get_user_model().objects.create_user(username="staff", password="x", is_staff=True)

    def test_requires_staff(self):
        response = self.client.get(reverse("verification"))
        self.assertEqual(response.status_code, 302)

    def test_renders_for_staff(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("verification"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Поверка приборов учёта")
        self.assertContains(response, "HVS-0001")


class ExportTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-0001"
        )
        Reading.objects.create(meter=self.meter, period=date(2026, 10, 1), value=10)
        Reading.objects.create(meter=self.meter, period=date(2026, 11, 1), value=15)
        self.staff = get_user_model().objects.create_user(username="staff", password="x", is_staff=True)

    def test_page_requires_staff(self):
        response = self.client.get(reverse("export_page"))
        self.assertEqual(response.status_code, 302)

    def test_export_builds_xlsx(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("export_readings"), {"period": "2026-11"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        workbook = load_workbook(BytesIO(response.content))
        sheet = workbook.active
        self.assertEqual(sheet["A1"].value, "Показания приборов учёта за 11.2026")
        self.assertEqual(sheet["A3"].value, "Квартира")
        self.assertEqual(sheet["A4"].value, "1")
        self.assertEqual(sheet["D4"].value, 15)
        self.assertEqual(sheet["E4"].value, 10)
        self.assertEqual(sheet["F4"].value, 5)
        self.assertEqual(sheet["A5"].value, None)
