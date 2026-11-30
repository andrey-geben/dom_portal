from unittest.mock import patch
from datetime import date
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import House, Person
from giszhkh.client import probe
from giszhkh.models import GisSettings


class GisSettingsTests(TestCase):
    def test_singleton(self):
        first = GisSettings.get()
        second = GisSettings.get()

        self.assertEqual(first.pk, 1)
        self.assertEqual(second.pk, 1)
        self.assertEqual(GisSettings.objects.count(), 1)

    def test_disabled_is_not_configured(self):
        settings_obj = GisSettings.get()
        settings_obj.org_guid = "guid"

        self.assertFalse(settings_obj.is_configured)

    def test_default_endpoint_by_environment(self):
        settings_obj = GisSettings(environment="test", endpoint_url="")
        self.assertIn("dom-test.gosuslugi.ru", settings_obj.effective_endpoint)

        settings_obj.environment = "prod"
        self.assertIn("dom.gosuslugi.ru", settings_obj.effective_endpoint)

    def test_endpoint_override(self):
        settings_obj = GisSettings(endpoint_url="https://example.org/soap")

        self.assertEqual(settings_obj.effective_endpoint, "https://example.org/soap")


class GisProbeTests(TestCase):
    def test_probe_without_config(self):
        settings_obj = GisSettings.get()

        ok, message = probe(settings_obj)

        self.assertFalse(ok)
        self.assertIn("выключена", message.lower())

    def test_probe_requires_org_guid(self):
        settings_obj = GisSettings.get()
        settings_obj.is_enabled = True
        settings_obj.org_guid = ""

        ok, message = probe(settings_obj)

        self.assertFalse(ok)
        self.assertIn("orgPPAGUID", message)

    @patch("giszhkh.client.requests.get")
    def test_probe_success(self, mocked_get):
        response = Mock(status_code=200)
        mocked_get.return_value = response

        settings_obj = GisSettings.get()
        settings_obj.is_enabled = True
        settings_obj.org_guid = "guid-123"
        settings_obj.save()

        ok, message = probe(settings_obj)

        self.assertTrue(ok)
        settings_obj.refresh_from_db()
        self.assertTrue(settings_obj.last_check_ok)
        self.assertIsNotNone(settings_obj.last_check_at)

    @patch("giszhkh.client.requests.get")
    def test_probe_http_error(self, mocked_get):
        mocked_get.return_value = Mock(status_code=503)

        settings_obj = GisSettings.get()
        settings_obj.is_enabled = True
        settings_obj.org_guid = "guid-123"
        settings_obj.save()

        ok, message = probe(settings_obj)

        self.assertFalse(ok)
        self.assertIn("503", message)


SAMPLE_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope">
  <soap:Body>
    <getHouseListResponse xmlns="http://dom.gosuslugi.ru/ogkh/common/types">
      <House>
        <guid>house-1</guid>
        <address>ul. Sadovaya, 52</address>
        <city>Nizhny Tagil</city>
        <floors>14</floors>
        <entrances>1</entrances>
        <yearBuilt>2003</yearBuilt>
        <totalArea>6216.13</totalArea>
        <cadastralNumber>66:56:0601008:500</cadastralNumber>
      </House>
      <House>
        <guid>house-2</guid>
        <address>ul. Sadovaya, 54</address>
        <city>Nizhny Tagil</city>
        <floors>9</floors>
      </House>
    </getHouseListResponse>
  </soap:Body>
</soap:Envelope>"""


class ParseHousesTests(TestCase):
    def test_parse_soap_response(self):
        from giszhkh.client import parse_houses

        houses = parse_houses(SAMPLE_XML)

        self.assertEqual(len(houses), 2)
        self.assertEqual(houses[0]["guid"], "house-1")
        self.assertEqual(houses[0]["floors"], "14")
        self.assertEqual(houses[0]["cadastral"], "66:56:0601008:500")

    def test_parse_garbage(self):
        from giszhkh.client import GisError, parse_houses

        with self.assertRaises(GisError):
            parse_houses(b"not xml")


class SyncHousesTests(TestCase):
    def setUp(self):
        self.settings_obj = GisSettings.get()
        self.settings_obj.is_enabled = True
        self.settings_obj.org_guid = "org-guid"
        self.settings_obj.save()

    @patch("giszhkh.sync.geocode", return_value={"lat": 57.9, "lon": 59.99})
    @patch("giszhkh.sync.fetch_payload", return_value=([
        {"guid": "h-1", "address": "ул. Садовая, 52", "city": "Нижний Тагил", "floors": "14"},
        {"guid": "h-2", "address": "ул. Садовая, 54", "city": "Нижний Тагил", "floors": "9"},
    ], {"name": "ТСЖ «На садовой»", "phone": "+7 (3435) 41-20-52", "email": "info@sadovaya52.ru"}))
    def test_sync_creates_houses_with_coordinates(self, mocked_fetch, mocked_geocode):
        from core.models import House, Person, PortalSettings
        from giszhkh.sync import sync_houses

        message = sync_houses(force=True)

        self.assertEqual(House.objects.count(), 2)
        self.assertIn("Новых: 2", message)
        house = House.objects.get(gis_guid="h-1")
        self.assertTrue(house.has_coords)
        self.assertEqual(house.floors, 14)
        self.assertEqual(house.data_source, House.Source.GIS)
        self.assertEqual(PortalSettings.get().company_name, "ТСЖ «На садовой»")
        portal = PortalSettings.get()
        self.assertEqual(portal.company_phone, "+7 (3435) 41-20-52")
        self.assertEqual(portal.company_email, "info@sadovaya52.ru")

    @patch("giszhkh.sync.geocode", return_value={"lat": 57.9, "lon": 59.99})
    @patch("giszhkh.sync.fetch_payload", return_value=([
        {"guid": "h-1", "address": "ул. Садовая, 52", "city": "Нижний Тагил"},
    ], {}))
    def test_second_sync_within_interval_is_skipped(self, mocked_fetch, mocked_geocode):
        from giszhkh.sync import sync_houses

        sync_houses(force=True)
        message = sync_houses()

        self.assertIn("не требуется", message)
        self.assertEqual(mocked_fetch.call_count, 1)

    @patch("giszhkh.sync.geocode", return_value={"lat": 57.9, "lon": 59.99})
    @patch("giszhkh.sync.fetch_payload", return_value=([
        {"guid": "h-1", "address": "ул. Садовая, 52", "city": "Нижний Тагил", "floors": "14"},
    ], {}))
    def test_repeat_force_updates_instead_of_duplicating(self, mocked_fetch, mocked_geocode):
        from core.models import House, Person
        from giszhkh.sync import sync_houses

        sync_houses(force=True)
        message = sync_houses(force=True)

        self.assertEqual(House.objects.count(), 1)
        self.assertIn("обновлено: 1", message)

    @patch("giszhkh.sync.fetch_payload", side_effect=__import__("giszhkh.client", fromlist=["GisError"]).GisError("нет связи"))
    def test_sync_error_is_recorded(self, mocked_fetch):
        from giszhkh.sync import sync_houses

        message = sync_houses(force=True)

        self.assertIn("Ошибка", message)
        self.settings_obj.refresh_from_db()
        self.assertFalse(self.settings_obj.last_sync_ok)

    @patch("giszhkh.sync.geocode", return_value={"lat": 57.9, "lon": 59.99})
    @patch("giszhkh.sync.fetch_payload", return_value=([
        {"guid": "h-9", "address": "ул. Садовая, 60", "city": "Нижний Тагил"},
    ], {"name": "ООО «ГИС-Управление»"}))
    def test_manual_company_name_not_overwritten(self, mocked_fetch, mocked_geocode):
        from core.models import PortalSettings
        from giszhkh.sync import sync_houses

        portal = PortalSettings.get()
        portal.company_name = "ТСЖ «Ручное»"
        portal.save()

        sync_houses(force=True)

        self.assertEqual(PortalSettings.get().company_name, "ТСЖ «Ручное»")


class OrganizationNameTests(TestCase):
    def test_parse_organization_name(self):
        from giszhkh.client import parse_organization_name

        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <root><Organization><shortName>TSZh "Na sadovoy"</shortName>
        <phone>+7 3435 00-00-00</phone><email>mail@example.ru</email>
        <address>ul. Sadovaya, 52</address></Organization></root>"""

        self.assertEqual(parse_organization_name(xml), 'TSZh "Na sadovoy"')

        from giszhkh.client import parse_organization

        contacts = parse_organization(xml)
        self.assertEqual(contacts["phone"], "+7 3435 00-00-00")
        self.assertEqual(contacts["email"], "mail@example.ru")
        self.assertEqual(contacts["address"], "ul. Sadovaya, 52")

    def test_parse_without_organization(self):
        from giszhkh.client import parse_organization_name

        self.assertEqual(parse_organization_name(b"<root><House/></root>"), "")
        self.assertEqual(parse_organization_name(b"broken"), "")


class OutboxTests(TestCase):
    def setUp(self):
        from core.models import House, Person, Person, Premise
        from meters.models import Meter, Reading
        from giszhkh.models import GisSettings

        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="3", area=40)
        self.meter = Meter.objects.create(
            premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-GIS-1", mpi_months=72
        )
        self.reading = Reading.objects.create(
            meter=self.meter, period=date(2026, 11, 1), value=42
        )
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = True
        settings.save()

    def test_reading_enqueued_and_flushed(self):
        from django.core.management import call_command
        from giszhkh.models import GisMessage
        from giszhkh.outbox import enqueue_reading

        message = enqueue_reading(self.reading)
        self.assertEqual(message.status, GisMessage.Status.PENDING)
        self.assertIn("HVS-GIS-1", message.payload)

        call_command("gis_flush", verbosity=0)

        message.refresh_from_db()
        self.assertEqual(message.status, GisMessage.Status.SENT)
        self.assertTrue(message.sent_at)

    def test_retry_errors(self):
        from django.core.management import call_command
        from giszhkh.models import GisMessage

        message = GisMessage.objects.create(kind=GisMessage.Kind.TICKET, object_id=1, payload="<x/>",
                                            status=GisMessage.Status.ERROR)
        call_command("gis_flush", "--retry-errors", verbosity=0)
        message.refresh_from_db()
        self.assertEqual(message.status, GisMessage.Status.SENT)


class IntegrationLogTests(TestCase):
    def setUp(self):
        from core.models import House, Person
        from giszhkh.models import GisMessage, GisSettings

        House.objects.create(address="ул. Садовая, 52")
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = False
        settings.endpoint_url = "https://gis.example.ru/send"
        settings.save()
        self.message = GisMessage.objects.create(
            kind=GisMessage.Kind.READING, object_id=1, payload="<MeterReading/>"
        )

    @patch("requests.post")
    def test_successful_exchange_logged(self, mocked_post):
        from unittest.mock import Mock

        from giszhkh.models import GisExchangeLog
        from giszhkh.outbox import send_now

        mocked_post.return_value = Mock(ok=True, status_code=200, text="<ok/>")
        self.assertTrue(send_now(self.message))

        record = GisExchangeLog.objects.get()
        self.assertTrue(record.ok)
        self.assertEqual(record.response_status, 200)
        self.assertIn("MeterReading", record.request_body)
        self.assertIn("<ok/>", record.response_body)

    @patch("requests.post")
    def test_failed_exchange_logged(self, mocked_post):
        from unittest.mock import Mock

        from giszhkh.models import GisExchangeLog
        from giszhkh.outbox import send_now

        mocked_post.return_value = Mock(ok=False, status_code=500, text="<error/>")
        self.assertFalse(send_now(self.message))

        record = GisExchangeLog.objects.get()
        self.assertFalse(record.ok)
        self.assertEqual(record.response_status, 500)


class GisCheckPageTests(TestCase):
    def setUp(self):
        from giszhkh.models import GisSettings

        self.staff = get_user_model().objects.create_user(username="gis_check", is_staff=True)
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = True
        settings.org_guid = "00000000-0000-0000-0000-000000000001"
        settings.save()

    def test_check_page_and_button(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("desk_gis"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Проверить подключение")

    def test_mock_check_reports_success(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("desk_gis"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Демо-режим")
        self.assertContains(response, "подключение работает")

    def test_page_requires_staff(self):
        resident = get_user_model().objects.create_user(username="+79000001301")
        Person.objects.create(full_name="Проверов П. П.", phone="+7 900 000-13-01", user=resident)
        self.client.force_login(resident)

        self.assertEqual(self.client.get(reverse("desk_gis")).status_code, 302)


class GisProfilesTests(TestCase):
    def setUp(self):
        from giszhkh.models import GisSettings

        self.staff = get_user_model().objects.create_user(username="gis_prof", is_staff=True)
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = True
        settings.environment = "test"
        settings.endpoint_url = ""
        settings.save()

    def test_environment_switch(self):
        from giszhkh.models import GisSettings

        self.client.force_login(self.staff)
        self.client.post(reverse("desk_gis_switch"))

        settings = GisSettings.get()
        self.assertEqual(settings.environment, "prod")
        self.assertTrue(settings.endpoint_url)

    def test_test_message_in_mock(self):
        from giszhkh.models import GisMessage

        self.client.force_login(self.staff)
        self.client.post(reverse("desk_gis_test_message"))

        message = GisMessage.objects.filter(object_id=0).first()
        self.assertIsNotNone(message)
        self.assertEqual(message.status, GisMessage.Status.SENT)
        self.assertIn("TEST-DIAG-001", message.payload)

    def test_certificate_inspection(self):
        import datetime

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from django.core.files.uploadedfile import SimpleUploadedFile

        from giszhkh.client import inspect_certificate
        from giszhkh.models import GisSettings

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "portal-test")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1))
            .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30))
            .sign(key, hashes.SHA256())
        )
        pem = cert.public_bytes(serialization.Encoding.PEM)

        settings = GisSettings.get()
        settings.certificate.save("test.pem", SimpleUploadedFile("test.pem", pem), save=True)

        info = inspect_certificate(settings)
        self.assertTrue(info["ok"])
        self.assertEqual(len(info["certificates"]), 1)
        self.assertIn("portal-test", info["certificates"][0]["subject"])
