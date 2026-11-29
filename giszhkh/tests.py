from unittest.mock import Mock, patch

from django.test import TestCase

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
