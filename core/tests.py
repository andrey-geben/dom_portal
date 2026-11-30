from datetime import date, timedelta
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.geo import GeocodeError
from core.models import (
    House,
    Ownership,
    Person,
    PortalSettings,
    Premise,
    ReadingDelegation,
    RegistrationRequest,
    Tenancy,
)
from meters.models import Meter, Reading
from meters.services import meter_history, summarize_history


class HomePageTests(TestCase):
    def test_home_renders_without_house(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Дом · Портал")

    def test_house_detail_shows_stats(self):
        house = House.objects.create(address="ул. Садовая, 52")
        Premise.objects.create(house=house, number="1", floor=1, area=40)
        Premise.objects.create(house=house, number="2", floor=1, area=55)

        response = self.client.get(reverse("house_detail", args=[house.pk]))

        self.assertContains(response, "ул. Садовая, 52")
        self.assertEqual(response.context["apartments"], 2)

    def test_home_lists_houses(self):
        House.objects.create(address="ул. Садовая, 52")

        response = self.client.get(reverse("home"))

        self.assertContains(response, "ул. Садовая, 52")

    def test_plate_uses_configured_company(self):
        House.objects.create(address="ул. Садовая, 52", management="ТСЖ «На садовой»")
        portal = PortalSettings.get()
        portal.company_name = "ООО «Управдом»"
        portal.save()

        response = self.client.get(reverse("home"))

        self.assertContains(response, "ООО «Управдом»")
        self.assertNotContains(response, "ТСЖ «На садовой»")

    def test_plate_falls_back_to_house_management(self):
        House.objects.create(address="ул. Садовая, 52", management="ТСЖ «На садовой»")

        response = self.client.get(reverse("home"))

        self.assertContains(response, "ТСЖ «На садовой»")

    def test_contacts_from_portal_settings_win(self):
        House.objects.create(
            address="ул. Садовая, 52",
            management="ТСЖ «На садовой»",
            management_phone="+7 000 000-00-00",
            emergency_phone="+7 000 000-00-11",
        )
        portal = PortalSettings.get()
        portal.company_name = "ООО «УК Новый дом»"
        portal.company_phone = "+7 (3435) 99-99-99"
        portal.company_email = "uk@example.ru"
        portal.emergency_phone = "+7 (3435) 77-77-77"
        portal.save()

        response = self.client.get(reverse("home"))

        self.assertContains(response, "ООО «УК Новый дом»")
        self.assertContains(response, "+7 (3435) 99-99-99")
        self.assertContains(response, "uk@example.ru")
        self.assertContains(response, "+7 (3435) 77-77-77")
        self.assertNotContains(response, "+7 000 000-00-00")

    def test_contacts_fall_back_to_house(self):
        House.objects.create(
            address="ул. Садовая, 52",
            management="ТСЖ «На садовой»",
            management_phone="+7 (3435) 41-20-52",
            emergency_phone="+7 (3435) 41-20-99",
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, "+7 (3435) 41-20-52")
        self.assertContains(response, "+7 (3435) 41-20-99")

    def test_home_shows_contacts_and_emergency(self):
        House.objects.create(
            address="ул. Садовая, 52",
            management="ТСЖ «На садовой»",
            management_phone="+7 (3435) 41-20-52",
            emergency_phone="+7 (3435) 41-20-99",
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Аварийные службы")
        self.assertContains(response, "112")
        self.assertContains(response, "41-20-52")
        self.assertContains(response, "41-20-99")

    def test_home_passes_yandex_key(self):
        House.objects.create(address="ул. Садовая, 52", latitude="57.9", longitude="59.99")
        PortalSettings.objects.create(yandex_maps_api_key="test-key-123")

        response = self.client.get(reverse("home"))

        self.assertEqual(response.context["yandex_key"], "test-key-123")
        self.assertContains(response, "api-maps.yandex.ru")

    def test_yandex_key_empty_by_default(self):
        House.objects.create(address="ул. Садовая, 52", latitude="57.9", longitude="59.99")

        response = self.client.get(reverse("home"))

        self.assertEqual(response.context["yandex_key"], "")


class PhoneLoginTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000001")
        self.person = Person.objects.create(full_name="Иванов И. И.", phone="+7 900 000-00-01", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)

    def test_login_by_phone_in_any_format(self):
        response = self.client.post(reverse("login"), {"phone": "8 (900) 000-00-01"})

        self.assertRedirects(response, reverse("my_meters"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_unknown_phone_shows_error(self):
        response = self.client.post(reverse("login"), {"phone": "+7 900 000-00-99"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Номер не найден")

    def test_my_page_requires_login(self):
        response = self.client.get(reverse("my_meters"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])


class ReadingSubmitTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000002")
        self.person = Person.objects.create(full_name="Петров П. П.", phone="+7 900 000-00-02", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-0001")
        self.period = date.today().replace(day=1)
        self.previous_period = (self.period - timedelta(days=1)).replace(day=1)
        Reading.objects.create(meter=self.meter, period=self.previous_period, value=100)
        self.client.force_login(self.user)

    def test_lower_reading_is_rejected(self):
        response = self.client.post(reverse("submit_reading"), {"meter": self.meter.pk, "value": "90"})

        self.assertRedirects(response, reverse("my_meters"))
        self.assertFalse(Reading.objects.filter(meter=self.meter, period=self.period).exists())

    def test_valid_reading_is_saved(self):
        response = self.client.post(reverse("submit_reading"), {"meter": self.meter.pk, "value": "105,5"})

        self.assertRedirects(response, reverse("my_meters"))
        reading = Reading.objects.get(meter=self.meter, period=self.period)
        self.assertEqual(str(reading.value), "105.500")
        self.assertEqual(reading.source, Reading.Source.RESIDENT)
        self.assertEqual(reading.status, Reading.Status.CONFIRMED)

    def test_foreign_meter_is_forbidden(self):
        other_house = House.objects.create(address="другой дом")
        other_premise = Premise.objects.create(house=other_house, number="9", area=30)
        other_meter = Meter.objects.create(premise=other_premise, kind=Meter.Kind.COLD_WATER, serial="HVS-9999")

        response = self.client.post(reverse("submit_reading"), {"meter": other_meter.pk, "value": "10"})

        self.assertEqual(response.status_code, 403)


class RegistrationTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="42", area=40)
        self.staff = get_user_model().objects.create_user(username="staff", password="x", is_staff=True)

    def payload(self, **kwargs):
        data = {
            "full_name": "Новиков Н. Н.",
            "phone": "+7 900 000-00-42",
            "email": "novikov@example.ru",
            "premise_number": "42",
            "comment": "",
            "consent": "on",
        }
        data.update(kwargs)
        return data

    def test_register_creates_pending_request_only(self):
        response = self.client.post(reverse("register"), self.payload())

        self.assertRedirects(response, reverse("login"))
        registration = RegistrationRequest.objects.get()
        self.assertEqual(registration.status, RegistrationRequest.Status.PENDING)
        self.assertFalse(Person.objects.filter(phone_normalized="+79000000042").exists())

    def test_unknown_premise_rejected(self):
        response = self.client.post(reverse("register"), self.payload(premise_number="999"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "не найдена")
        self.assertEqual(RegistrationRequest.objects.count(), 0)

    def test_consent_required(self):
        data = self.payload()
        data.pop("consent")
        response = self.client.post(reverse("register"), data)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(RegistrationRequest.objects.count(), 0)

    def test_staff_page_requires_staff(self):
        response = self.client.get(reverse("registrations"))

        self.assertEqual(response.status_code, 302)

    def test_approve_creates_person_and_allows_login(self):
        registration = RegistrationRequest.objects.create(
            full_name="Новиков Н. Н.", phone="+7 900 000-00-42", premise_number="42"
        )
        self.client.force_login(self.staff)

        response = self.client.post(reverse("registrations"), {"id": registration.pk, "action": "approve"})

        self.assertRedirects(response, reverse("registrations"))
        registration.refresh_from_db()
        self.assertEqual(registration.status, RegistrationRequest.Status.APPROVED)
        person = Person.objects.get(phone_normalized="+79000000042")
        self.assertIsNotNone(person.user)
        self.assertTrue(Ownership.objects.filter(premise=self.premise, person=person).exists())

        self.client.logout()
        login_response = self.client.post(reverse("login"), {"phone": "+7 900 000-00-42"})
        self.assertRedirects(login_response, reverse("my_meters"))

    def test_reject_creates_nothing(self):
        registration = RegistrationRequest.objects.create(
            full_name="Новиков Н. Н.", phone="+7 900 000-00-42", premise_number="42"
        )
        self.client.force_login(self.staff)

        self.client.post(reverse("registrations"), {"id": registration.pk, "action": "reject"})

        registration.refresh_from_db()
        self.assertEqual(registration.status, RegistrationRequest.Status.REJECTED)
        self.assertFalse(Person.objects.filter(phone_normalized="+79000000042").exists())


class DeskTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="desk_staff", password="x", is_staff=True)

    def test_requires_staff(self):
        response = self.client.get(reverse("desk"))
        self.assertEqual(response.status_code, 302)

    def test_renders_for_staff(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("desk"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Панель правления")
        self.assertContains(response, "Выгрузка показаний")


class MeterHistoryTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000005")
        self.person = Person.objects.create(full_name="Орлов О. О.", phone="+7 900 000-00-05", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.meter = Meter.objects.create(premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-0005")
        for period, value in (
            (date(2026, 8, 1), 100),
            (date(2026, 9, 1), 110),
            (date(2026, 10, 1), 120),
            (date(2026, 11, 1), 170),
        ):
            Reading.objects.create(meter=self.meter, period=period, value=value)

    def test_deltas_and_anomaly(self):
        summary = summarize_history(meter_history(self.meter))

        deltas = [row["delta"] for row in summary["rows"]]
        self.assertEqual(deltas[0], None)
        self.assertEqual(deltas[1:], [10, 10, 50])
        self.assertTrue(summary["rows"][-1]["anomaly"])
        self.assertFalse(summary["rows"][1]["anomaly"])
        self.assertEqual(summary["anomalies"], 1)

    def test_page_shows_history(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("meter_detail", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "HVS-0005")
        self.assertContains(response, "аномалия")

    def test_foreign_meter_not_found(self):
        other_user = get_user_model().objects.create_user(username="+79000000006")
        self.client.force_login(other_user)

        response = self.client.get(reverse("meter_detail", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 404)


class AboutPageTests(TestCase):
    def test_about_opens_for_anonymous(self):
        response = self.client.get(reverse("about"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Дом-Портал")
        self.assertContains(response, "Что умеет портал")

    def test_setup_section_only_for_staff(self):
        response = self.client.get(reverse("about"))
        self.assertNotContains(response, "Подключение VHS")

        staff = get_user_model().objects.create_user(username="about_staff", password="x", is_staff=True)
        self.client.force_login(staff)
        response = self.client.get(reverse("about"))

        self.assertContains(response, "Подключение VHS")
        self.assertContains(response, "send_inspection_reminders")


class HouseMapTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="map_staff", password="x", is_staff=True)

    def test_home_shows_map_with_coordinates(self):
        House.objects.create(
            address="ул. Садовая, 52",
            latitude="57.900093",
            longitude="59.996349",
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, 'id="map"')
        self.assertContains(response, "57.900093")

    def test_home_without_coordinates(self):
        House.objects.create(address="ул. Без координат")

        response = self.client.get(reverse("home"))

        self.assertContains(response, "На карте пока нет домов")

    def test_house_new_requires_staff(self):
        self.assertEqual(self.client.get(reverse("house_new")).status_code, 302)

    def test_lookup_prefills_coordinates(self):
        self.client.force_login(self.staff)
        found = {
            "lat": 57.9,
            "lon": 59.99,
            "display_name": "ул. Садовая, 52",
            "city": "Нижний Тагил",
            "postcode": "622013",
        }

        with patch("core.views.geocode", return_value=found):
            response = self.client.post(
                reverse("house_new"),
                {"action": "lookup", "city": "Нижний Тагил", "address": "Садовая 52"},
            )

        self.assertContains(response, "Найдено")
        self.assertContains(response, 'name="latitude" value="57.9"')

    def test_lookup_error_is_shown(self):
        self.client.force_login(self.staff)

        with patch("core.views.geocode", side_effect=GeocodeError("Адрес не найден")):
            response = self.client.post(
                reverse("house_new"),
                {"action": "lookup", "city": "Нижний Тагил", "address": "нет такого"},
            )

        self.assertContains(response, "Адрес не найден")

    def test_save_creates_house_with_source(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("house_new"),
            {
                "action": "save",
                "city": "Нижний Тагил",
                "address": "ул. Садовая, 53",
                "floors": "9",
                "entrances": "2",
                "latitude": "57.9",
                "longitude": "59.99",
            },
        )

        house = House.objects.get(address="ул. Садовая, 53")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(house.data_source, House.Source.OSM)
        self.assertEqual(house.floors, 9)


YANDEX_GEOCODE_RESPONSE = {
    "response": {
        "GeoObjectCollection": {
            "featureMember": [
                {
                    "GeoObject": {
                        "Point": {"pos": "59.996349 57.900093"},
                        "name": "улица Садовая, 52",
                        "metaDataProperty": {
                            "GeocoderMetaData": {
                                "text": "Россия, Нижний Тагил, улица Садовая, 52",
                                "Address": {
                                    "postal_code": "622013",
                                    "Components": [
                                        {"kind": "locality", "name": "Нижний Тагил"},
                                        {"kind": "street", "name": "улица Садовая"},
                                        {"kind": "house", "name": "52"},
                                    ],
                                },
                            }
                        },
                    }
                }
            ]
        }
    }
}


class YandexGeocodeTests(TestCase):
    def test_without_key_raises(self):
        from core.geo import GeocodeError, geocode

        with self.assertRaises(GeocodeError):
            geocode("улица Садовая, 52", "Нижний Тагил")

    @patch("core.geo.requests.get")
    def test_parses_yandex_response(self, mocked_get):
        from core.geo import geocode

        mocked_get.return_value = Mock(status_code=200, json=lambda: YANDEX_GEOCODE_RESPONSE)

        portal = PortalSettings.get()
        portal.yandex_maps_api_key = "test-key"
        portal.save()

        result = geocode("улица Садовая, 52", "Нижний Тагил")

        self.assertAlmostEqual(result["lat"], 57.900093, places=5)
        self.assertAlmostEqual(result["lon"], 59.996349, places=5)
        self.assertEqual(result["city"], "Нижний Тагил")
        self.assertEqual(result["house_number"], "52")
        self.assertEqual(result["postcode"], "622013")

    @patch("core.geo.requests.get")
    def test_empty_result_raises(self, mocked_get):
        from core.geo import GeocodeError, geocode

        mocked_get.return_value = Mock(
            status_code=200, json=lambda: {"response": {"GeoObjectCollection": {"featureMember": []}}}
        )

        portal = PortalSettings.get()
        portal.yandex_maps_api_key = "test-key"
        portal.save()

        with self.assertRaises(GeocodeError):
            geocode("несуществующий адрес")


class ConsoleTests(TestCase):
    def setUp(self):
        self.superuser = get_user_model().objects.create_user(
            username="console_admin", password="x", is_staff=True, is_superuser=True
        )
        self.staff = get_user_model().objects.create_user(
            username="console_staff", password="x", is_staff=True
        )

    def test_only_superuser(self):
        self.client.force_login(self.staff)
        response = self.client.get("/admin/console/")
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.superuser)
        response = self.client.get("/admin/console/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Обновить структуру базы")
        self.assertContains(response, "Напоминания об осмотрах")

    def test_unknown_command_rejected(self):
        from core.models import CommandLog

        self.client.force_login(self.superuser)

        self.client.post("/admin/console/", {"command": "shell", "confirm": "1"}, follow=True)

        self.assertEqual(CommandLog.objects.count(), 0)

    def test_dangerous_command_requires_confirm(self):
        from core.models import CommandLog

        self.client.force_login(self.superuser)

        self.client.post("/admin/console/", {"command": "migrate"}, follow=True)

        self.assertEqual(CommandLog.objects.count(), 0)

    @patch("core.console.subprocess.run")
    def test_command_runs_and_logs(self, mocked_run):
        from core.models import CommandLog

        mocked_run.return_value = Mock(returncode=0, stdout="OK", stderr="")
        self.client.force_login(self.superuser)

        self.client.post(
            "/admin/console/",
            {"command": "migrate", "confirm": "1"},
            follow=True,
        )

        log = CommandLog.objects.get()
        self.assertTrue(log.ok)
        self.assertEqual(log.command, "migrate")
        self.assertIn("OK", log.output)
        self.assertEqual(log.user, self.superuser)


class DeskAccessTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)

    def make_user(self, username, role):
        user = get_user_model().objects.create_user(username=username)
        person = Person.objects.create(full_name=f"Роль {role}", phone="", user=user, role=role)
        Ownership.objects.create(premise=self.premise, person=person)
        return user

    def test_resident_has_no_desk_access(self):
        user = self.make_user("+79000000051", Person.Role.RESIDENT)
        self.client.force_login(user)

        response = self.client.get(reverse("desk"))

        self.assertEqual(response.status_code, 302)

    def test_activist_opens_desk(self):
        user = self.make_user("+79000000052", Person.Role.ACTIVIST)
        self.client.force_login(user)

        response = self.client.get(reverse("desk"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Доступ активиста")

    def test_uk_employee_opens_desk_tickets(self):
        user = self.make_user("+79000000053", Person.Role.UK)
        self.client.force_login(user)

        response = self.client.get(reverse("desk_tickets"))

        self.assertEqual(response.status_code, 200)


class AuditAndConsentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="+79000000101")
        Person.objects.create(full_name="Аудитов А. А.", phone="+7 900 000-01-01", user=self.user)
        self.staff = get_user_model().objects.create_user(
            username="audit_staff", password="x", is_staff=True
        )
        self.house = House.objects.create(address="ул. Садовая, 52")
        Premise.objects.create(house=self.house, number="10", area=40)

    def test_audit_logs_authenticated_access(self):
        from core.models import AuditEvent

        self.client.force_login(self.user)
        self.client.get("/my/")

        self.assertTrue(AuditEvent.objects.filter(user=self.user).exists())
        event = AuditEvent.objects.filter(user=self.user).first()
        self.assertEqual(event.path, "/my/")

    def test_audit_is_immutable(self):
        from core.models import AuditEvent

        event = AuditEvent.objects.create(action=AuditEvent.Action.VIEW, object_type="test")
        event.note = "изменение"
        with self.assertRaises(ValueError):
            event.save()
        with self.assertRaises(ValueError):
            event.delete()

    def test_register_saves_consent(self):
        from core.models import ConsentRecord

        response = self.client.post(
            "/register/",
            {
                "full_name": "Согласов С. С.",
                "phone": "+7 900 000-01-02",
                "email": "consent@example.ru",
                "premise_number": "10",
                "comment": "",
                "consent": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        record = ConsentRecord.objects.get()
        self.assertEqual(record.version, "1.0")
        self.assertTrue(record.text_hash)
        self.assertTrue(record.phone_normalized.endswith("9000000102"))


class AccessRolesTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="5", area=40)
        self.meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-ACC-1", mpi_months=72
        )

        self.owner_user = get_user_model().objects.create_user(username="+79000000201")
        self.owner = Person.objects.create(full_name="Владелец", phone="+7 900 000-02-01", user=self.owner_user)
        Ownership.objects.create(premise=self.premise, person=self.owner)

        self.tenant_user = get_user_model().objects.create_user(username="+79000000202")
        self.tenant = Person.objects.create(
            full_name="Арендатор", phone="+7 900 000-02-02", user=self.tenant_user,
            role=Person.Role.TENANT,
        )
        self.tenancy = Tenancy.objects.create(
            premise=self.premise, tenant=self.tenant, owner=self.owner,
            can_submit_readings=False, is_active=True,
        )

        self.occupant_user = get_user_model().objects.create_user(username="+79000000203")
        self.occupant = Person.objects.create(
            full_name="Проживающий", phone="+7 900 000-02-03", user=self.occupant_user,
            role=Person.Role.OCCUPANT,
        )

    def submit(self, user):
        self.client.force_login(user)
        return self.client.post(reverse("submit_reading"), {"meter": self.meter.pk, "value": "10"})

    def test_tenant_without_permission_cannot_submit(self):
        self.submit(self.tenant_user)
        self.assertFalse(self.meter.readings.exists())

    def test_tenant_with_permission_can_submit(self):
        self.tenancy.can_submit_readings = True
        self.tenancy.save()

        self.submit(self.tenant_user)

        self.assertTrue(self.meter.readings.exists())

    def test_tenant_sees_meter_in_cabinet(self):
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse("my_meters"))

        self.assertContains(response, "HVS-ACC-1")
        self.assertContains(response, "арендатор")

    def test_occupant_needs_delegation(self):
        self.submit(self.occupant_user)
        self.assertFalse(self.meter.readings.exists())

        ReadingDelegation.objects.create(
            premise=self.premise, owner=self.owner, delegate=self.occupant, is_active=True
        )

        self.client.force_login(self.occupant_user)
        self.client.post(reverse("submit_reading"), {"meter": self.meter.pk, "value": "10"})
        self.assertTrue(self.meter.readings.exists())

    def test_stranger_cannot_open_meter(self):
        stranger = get_user_model().objects.create_user(username="+79000000204")
        Person.objects.create(full_name="Чужой", phone="+7 900 000-02-04", user=stranger)
        self.client.force_login(stranger)

        response = self.client.get(reverse("meter_detail", args=[self.meter.pk]))

        self.assertEqual(response.status_code, 404)

    def test_owner_keeps_full_access(self):
        self.submit(self.owner_user)
        self.assertTrue(self.meter.readings.exists())


class EsiaTests(TestCase):
    def setUp(self):
        from core.models import EsiaSettings

        self.house = House.objects.create(address="ул. Садовая, 52")
        self.user = get_user_model().objects.create_user(username="esia_user")
        self.person = Person.objects.create(
            full_name="Госуслугов Г. Г.", phone="+7 900 000-03-01",
            phone_normalized="+79000000301", user=self.user, esia_id="12345678900",
        )
        self.settings = EsiaSettings.get()
        self.settings.is_enabled = True
        self.settings.mock_mode = True
        self.settings.save()

    def test_mock_login_by_snils(self):
        response = self.client.post("/esia/login/", {"esia_id": "12345678900"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_unknown_snils_redirects_to_login(self):
        response = self.client.post("/esia/login/", {"esia_id": "00000000000"})

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_link_esia_to_self(self):
        other = Person.objects.create(full_name="Без ЕСИА", phone="+7 900 000-03-02")
        user = get_user_model().objects.create_user(username="link_user")
        other.user = user
        other.save()

        self.client.force_login(user)
        self.client.post("/my/esia/", {"esia_id": "98765432100"})

        other.refresh_from_db()
        self.assertEqual(other.esia_id, "98765432100")
        self.assertTrue(other.esia_linked_at)


class OperationsTests(TestCase):
    def test_backup_creates_file_and_rotates(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        work = tempfile.mkdtemp()
        call_command("backup_db", "--dir", work, "--keep", "2", verbosity=0)
        call_command("backup_db", "--dir", work, "--keep", "2", verbosity=0)
        call_command("backup_db", "--dir", work, "--keep", "2", verbosity=0)

        files = list(Path(work).glob("db-*"))
        self.assertLessEqual(len(files), 2)

    def test_security_check_runs(self):
        from django.core.management import call_command

        call_command("security_check", verbosity=0)


class OcrFramesTests(TestCase):
    def test_majority_vote(self):
        from unittest.mock import patch

        from core import ocr

        sequence = iter([
            {"digits": "004281", "mode": "lcd"},
            {"digits": "004281", "mode": "lcd"},
            {"digits": "00428", "mode": "lcd"},
        ])

        with patch.object(ocr, "recognize", side_effect=lambda data, mode="auto": next(sequence)):
            result = ocr.recognize_many([b"a", b"b", b"c"])

        self.assertEqual(result["digits"], "004281")
        self.assertEqual(result["votes"], 2)
        self.assertEqual(result["frames"], 3)

    def test_empty_frames(self):
        from core.ocr import recognize_many

        result = recognize_many([])
        self.assertEqual(result["digits"], "")
        self.assertEqual(result["frames"], 0)


class OwnershipProofTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile

        from django.test import override_settings

        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="7", area=50)
        self.user = get_user_model().objects.create_user(username="+79000000701")
        self.person = Person.objects.create(
            full_name="Правов П. П.", phone="+7 900 000-07-01", user=self.user
        )
        self.ownership = Ownership.objects.create(premise=self.premise, person=self.person)
        self.staff = get_user_model().objects.create_user(username="proof_staff", is_staff=True)
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self._shutil = shutil

    def tearDown(self):
        self.override.disable()
        self._shutil.rmtree(self.media, ignore_errors=True)

    def test_upload_and_approve_sets_verified(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import OwnershipProof

        self.client.force_login(self.user)
        self.client.post(
            "/my/ownership/",
            {"premise": self.premise.pk, "number": "ЕГРН-1",
             "document": SimpleUploadedFile("egrn.pdf", b"%PDF-1.4 test", content_type="application/pdf")},
        )

        proof = OwnershipProof.objects.get()
        self.assertEqual(proof.status, OwnershipProof.Status.PENDING)

        self.client.force_login(self.staff)
        self.client.post("/desk/proofs/", {"id": proof.pk, "action": "approve"})

        self.ownership.refresh_from_db()
        self.assertTrue(self.ownership.is_verified)
        proof.refresh_from_db()
        self.assertEqual(proof.status, OwnershipProof.Status.APPROVED)

    def test_reject_keeps_unverified(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import OwnershipProof

        self.client.force_login(self.user)
        self.client.post(
            "/my/ownership/",
            {"premise": self.premise.pk,
             "document": SimpleUploadedFile("scan.jpg", b"data" * 50, content_type="image/jpeg")},
        )
        proof = OwnershipProof.objects.get()

        self.client.force_login(self.staff)
        self.client.post("/desk/proofs/", {"id": proof.pk, "action": "reject", "comment": "Нечитаемо"})

        self.ownership.refresh_from_db()
        self.assertFalse(self.ownership.is_verified)

    def test_approval_sets_verified_until_one_year(self):
        from datetime import date as d
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import OwnershipProof

        self.client.force_login(self.user)
        self.client.post(
            "/my/ownership/",
            {"premise": self.premise.pk,
             "document": SimpleUploadedFile("e.pdf", b"%PDF-1.4 x", content_type="application/pdf")},
        )
        proof = OwnershipProof.objects.get()
        self.assertIn("Автосверка", proof.auto_check)

        self.client.force_login(self.staff)
        self.client.post("/desk/proofs/", {"id": proof.pk, "action": "approve"})

        self.ownership.refresh_from_db()
        self.assertIsNotNone(self.ownership.verified_until)
        self.assertGreaterEqual((self.ownership.verified_until - d.today()).days, 360)


class DemoPanelTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="demo_staff", is_staff=True)
        self.resident = get_user_model().objects.create_user(username="+79000000801")
        Person.objects.create(full_name="Демо", phone="+7 900 000-08-01", user=self.resident)

    def test_demo_page_staff_only(self):
        self.client.force_login(self.resident)
        self.assertEqual(self.client.get("/desk/demo/").status_code, 302)

        self.client.force_login(self.staff)
        response = self.client.get("/desk/demo/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Демо-панель платформы")

    def test_seed_demo_full_is_idempotent(self):
        from django.core.management import call_command
        from acts.models import Act
        from chat.models import Post
        from keys.models import Key
        from voting.models import Meeting

        call_command("seed_demo_full", verbosity=0)
        first = (Act.objects.count(), Meeting.objects.count(), Post.objects.count(), Key.objects.count())
        call_command("seed_demo_full", verbosity=0)
        second = (Act.objects.count(), Meeting.objects.count(), Post.objects.count(), Key.objects.count())
        self.assertEqual(first, second)


class DemoRegistryTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("admin", "a@example.ru", "admin")

    def test_seed_registers_and_purge_removes_only_demo(self):
        from django.core.management import call_command
        from core.demo import purge
        from core.models import DemoRecord

        call_command("seed_demo_full", verbosity=0)
        self.assertTrue(DemoRecord.objects.exists())

        admin = get_user_model().objects.get(username="admin")
        person = getattr(admin, "person", None)
        self.assertIsNotNone(person)
        self.assertTrue(person.ownerships.filter(is_verified=True).exists())

        House.objects.create(address="Реальный дом")
        purge()

        self.assertFalse(House.objects.filter(address="ул. Садовая, 52").exists())
        self.assertTrue(House.objects.filter(address="Реальный дом").exists())
        self.assertFalse(DemoRecord.objects.exists())

    def test_clear_requires_superuser(self):
        from core.models import House

        house = House.objects.create(address="Дом")
        staff = get_user_model().objects.create_user(username="demo_clear_staff", is_staff=True)
        self.client.force_login(staff)

        self.client.post("/desk/demo/clear/")

        self.assertTrue(House.objects.filter(pk=house.pk).exists())
