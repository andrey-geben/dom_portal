from datetime import date
from io import BytesIO
from pathlib import Path
import shutil
import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook
from PIL import Image

from core.models import House, Ownership, Person, Premise
from meters.models import Meter, MeterDocument, Reading, VerificationNotice
from meters.services import classify, send_reminders

TEST_MEDIA = Path(settings.BASE_DIR) / "test-media-meters"


def make_image(name: str = "meter.jpg") -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (40, 30), (60, 90, 140)).save(buffer, "JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def make_pdf(name: str = "passport.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, b"%PDF-1.4 test", content_type="application/pdf")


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
        self.assertEqual(sheet["C3"].value, "Тариф")
        self.assertEqual(sheet["A4"].value, "1")
        self.assertEqual(sheet["C4"].value, "—")
        self.assertEqual(sheet["D4"].value, "HVS-0001")
        self.assertEqual(sheet["E4"].value, 15)
        self.assertEqual(sheet["F4"].value, 10)
        self.assertEqual(sheet["G4"].value, 5)
        self.assertEqual(sheet["A5"].value, None)


@override_settings(MEDIA_ROOT=TEST_MEDIA)
class MeterSubmissionTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="40", floor=4, area=40)
        self.other_premise = Premise.objects.create(house=self.house, number="41", floor=4, area=40)
        self.user = get_user_model().objects.create_user(username="+79000000021")
        self.person = Person.objects.create(full_name="Петров П. П.", phone="+7 900 000-00-21", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.staff = get_user_model().objects.create_user(username="meter_staff", password="x", is_staff=True)

    def test_resident_submits_meter_with_documents(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("add_meter"),
            {
                "premise": self.premise.pk,
                "kind": Meter.Kind.COLD_WATER,
                "serial": "HVS-777",
                "model_name": "СГВ-15",
                "installed_on": "2024-05-01",
                "verified_on": "2024-05-01",
                "mpi_months": 72,
                "location": "Кухня",
                "photo": make_image(),
                "documents": make_pdf(),
            },
        )

        meter = Meter.objects.get(serial="HVS-777")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(meter.review_status, Meter.Review.PENDING)
        self.assertEqual(meter.submitted_by, self.person)
        self.assertTrue(meter.photo)
        self.assertEqual(MeterDocument.objects.filter(meter=meter).count(), 1)

    def test_cannot_use_foreign_premise(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("add_meter"),
            {
                "premise": self.other_premise.pk,
                "kind": Meter.Kind.COLD_WATER,
                "serial": "HVS-888",
                "mpi_months": 72,
            },
        )

        self.assertFalse(Meter.objects.filter(serial="HVS-888").exists())

    def test_staff_approves_meter(self):
        meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="HVS-999",
            review_status=Meter.Review.PENDING,
            submitted_by=self.person,
        )
        self.client.force_login(self.staff)

        self.client.post(reverse("desk_meters"), {"meter": meter.pk, "action": "approve"})

        meter.refresh_from_db()
        self.assertEqual(meter.review_status, Meter.Review.APPROVED)

    def test_reading_blocked_for_pending_meter(self):
        meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="HVS-555",
            review_status=Meter.Review.PENDING,
        )
        self.client.force_login(self.user)

        self.client.post(reverse("submit_reading"), {"meter": meter.pk, "value": "10"})

        self.assertFalse(meter.readings.exists())

    def submit_meter(self, kind, serial, two_tariff="on"):
        self.client.force_login(self.user)
        data = {
            "premise": self.premise.pk,
            "kind": kind,
            "serial": serial,
            "mpi_months": 72,
        }
        if two_tariff:
            data["is_two_tariff"] = "on"
        return self.client.post(reverse("add_meter"), data)

    def test_electricity_can_be_two_tariff(self):
        self.submit_meter(Meter.Kind.ELECTRICITY, "EL-T-100")

        meter = Meter.objects.get(serial="EL-T-100")
        self.assertTrue(meter.is_two_tariff)

    def test_water_cannot_be_two_tariff(self):
        self.submit_meter(Meter.Kind.COLD_WATER, "HVS-T-100")

        meter = Meter.objects.get(serial="HVS-T-100")
        self.assertFalse(meter.is_two_tariff)

    def test_form_has_tariff_checkbox(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("add_meter"))

        self.assertContains(response, 'id="id_is_two_tariff"')
        self.assertContains(response, "Двухтарифный счётчик")


class ScanMeterTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="40", floor=4, area=40)
        self.user = get_user_model().objects.create_user(username="+79000000031")
        self.person = Person.objects.create(full_name="Сканов С. С.", phone="+7 900 000-00-31", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.COLD_WATER,
            serial="SCAN-1",
            mpi_months=72,
        )

    def test_requires_login(self):
        response = self.client.get(reverse("scan_meter", args=[self.meter.pk]))
        self.assertEqual(response.status_code, 302)

    def test_owner_opens_camera_page(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("scan_meter", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'capture="environment"')
        self.assertContains(response, "Распознать цифры")
        self.assertContains(response, "Снять прибор")
        self.assertContains(response, "Загрузить фото прибора")
        self.assertContains(response, "tesseract")
        self.assertContains(response, 'id="cropControls"')
        self.assertContains(response, 'id="brightness"')
        self.assertContains(response, 'id="contrast"')
        self.assertContains(response, 'id="threshold"')
        self.assertContains(response, 'id="processed"')

    def test_meter_page_has_both_buttons(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("meter_detail", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"/my/meter/{self.meter.pk}/scan/?mode=camera")
        self.assertContains(response, f"/my/meter/{self.meter.pk}/scan/?mode=upload")

    def test_mode_upload_opens(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("scan_meter", args=[self.meter.pk]) + "?mode=upload"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'const mode = "upload"')

    def test_foreign_meter_not_found(self):
        other = get_user_model().objects.create_user(username="+79000000032")
        self.client.force_login(other)

        response = self.client.get(reverse("scan_meter", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 404)


class MeterWithoutResidentTests(TestCase):
    def test_staff_without_person_sees_stub(self):
        staff = get_user_model().objects.create_user(username="noperson_staff", password="x", is_staff=True)
        self.client.force_login(staff)

        response = self.client.get(reverse("add_meter"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "не привязана к жителю")

    def test_resident_still_gets_form(self):
        house = House.objects.create(address="ул. Садовая, 52")
        premise = Premise.objects.create(house=house, number="5", area=40)
        user = get_user_model().objects.create_user(username="+79000000041")
        person = Person.objects.create(full_name="Формов Ф. Ф.", phone="+7 900 000-00-41", user=user)
        Ownership.objects.create(premise=premise, person=person)
        self.client.force_login(user)

        response = self.client.get(reverse("add_meter"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Заводской номер")


class CommonMeterTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000042")
        self.person = Person.objects.create(full_name="Общий О. О.", phone="+7 900 000-00-42", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)

    def test_odpu_meter_is_common(self):
        meter = Meter.objects.create(
            house=self.house, kind=Meter.Kind.COLD_WATER, serial="ODPU-1", mpi_months=72
        )

        self.assertTrue(meter.is_common)
        self.assertIsNone(meter.premise_id)

    def test_regular_meter_gets_house_automatically(self):
        meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.HOT_WATER, serial="IPU-1", mpi_months=72
        )

        self.assertFalse(meter.is_common)
        self.assertEqual(meter.house_id, self.house.pk)

    def test_resident_cannot_submit_reading_for_odpu(self):
        meter = Meter.objects.create(
            house=self.house, kind=Meter.Kind.COLD_WATER, serial="ODPU-2", mpi_months=72
        )
        self.client.force_login(self.user)

        response = self.client.post(reverse("submit_reading"), {"meter": meter.pk, "value": "10"})

        self.assertEqual(response.status_code, 403)
        self.assertFalse(meter.readings.exists())


class TwoTariffTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="77", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000061")
        self.person = Person.objects.create(full_name="Тарифов Т. Т.", phone="+7 900 000-00-61", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.ELECTRICITY,
            serial="EL-TWO-1",
            mpi_months=48,
            is_two_tariff=True,
        )

    def submit(self, value, tariff=None):
        data = {"meter": self.meter.pk, "value": str(value)}
        if tariff is not None:
            data["tariff"] = tariff
        return self.client.post(reverse("submit_reading"), data)

    def test_two_tariffs_are_separate(self):
        self.client.force_login(self.user)

        self.submit(100, "t1")
        self.submit(50, "t2")

        values = dict(self.meter.readings.values_list("tariff", "value"))
        self.assertEqual(len(values), 2)
        self.assertEqual(int(values["t1"]), 100)
        self.assertEqual(int(values["t2"]), 50)

    def test_same_tariff_updates_not_duplicates(self):
        self.client.force_login(self.user)

        self.submit(100, "t1")
        self.submit(120, "t1")

        self.assertEqual(self.meter.readings.filter(tariff="t1").count(), 1)
        self.assertEqual(int(self.meter.readings.get(tariff="t1").value), 120)

    def test_single_tariff_meter_ignores_tariff_field(self):
        single = Meter.objects.create(
            premise=self.premise,
            kind=Meter.Kind.HOT_WATER,
            serial="GV-SINGLE-1",
            mpi_months=72,
        )
        self.client.force_login(self.user)

        self.client.post(reverse("submit_reading"), {"meter": single.pk, "value": "10", "tariff": "t1"})

        reading = single.readings.get()
        self.assertEqual(reading.tariff, "")

    def test_scan_page_shows_tariff_select(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("scan_meter", args=[self.meter.pk]))

        self.assertContains(response, 'name="tariff"')
        self.assertContains(response, "Т1 · день")
        self.assertContains(response, "Т2 · ночь")

    def test_cabinet_shows_both_tariffs(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("my_meters"))

        self.assertContains(response, "Т1/Т2")
        self.assertContains(response, 'name="tariff" value="t1"')
        self.assertContains(response, 'name="tariff" value="t2"')


class ReadingPhotoTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="88", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000071")
        self.person = Person.objects.create(full_name="Фотов Ф. Ф.", phone="+7 900 000-00-71", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-PHOTO-1", mpi_months=72
        )
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def payload(self):
        import base64

        raw = b"\xff\xd8\xff\xe0" + b"0" * 400
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode()

    def test_photo_from_frame_is_saved(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("submit_reading"),
            {"meter": self.meter.pk, "value": "123", "photo_data": self.payload()},
        )

        reading = self.meter.readings.get()
        self.assertTrue(reading.photo)
        self.assertTrue(Path(reading.photo.path).exists())

    def test_reading_without_photo_works(self):
        self.client.force_login(self.user)

        self.client.post(reverse("submit_reading"), {"meter": self.meter.pk, "value": "5"})

        reading = self.meter.readings.get()
        self.assertFalse(reading.photo)

    def test_meter_page_shows_photo_thumb(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse("submit_reading"),
            {"meter": self.meter.pk, "value": "123", "photo_data": self.payload()},
        )

        response = self.client.get(reverse("meter_detail", args=[self.meter.pk]))

        self.assertContains(response, "reading-thumb")

    def test_scan_page_has_dials(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("scan_meter", args=[self.meter.pk]))

        self.assertContains(response, 'id="dials"')
        self.assertContains(response, "dial-btn")
        self.assertContains(response, 'name="photo_data"')



class LateReadingTests(TestCase):
    def setUp(self):
        from core.models import PortalSettings
        from giszhkh.models import GisSettings

        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="12", area=40)
        self.user = get_user_model().objects.create_user(username="+79000001201")
        self.person = Person.objects.create(
            full_name="Позднов П. П.", phone="+7 900 000-12-01",
            phone_normalized="+79000001201", user=self.user,
        )
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-LATE-1", mpi_months=72
        )
        portal = PortalSettings.get()
        portal.readings_deadline_day = 1
        portal.save()
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = True
        settings.save()

    def test_late_reading_marked_and_sent_to_gis(self):
        from giszhkh.models import GisMessage

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("submit_reading"), {"meter": self.meter.pk, "value": "15"}, follow=True
        )

        reading = self.meter.readings.get()
        self.assertTrue(reading.is_late)
        self.assertContains(response, "с пометкой о просрочке")
        message = GisMessage.objects.filter(kind=GisMessage.Kind.READING).first()
        self.assertIsNotNone(message)
        self.assertEqual(message.status, GisMessage.Status.SENT)
