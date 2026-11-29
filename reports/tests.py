from django.test import TestCase
from django.urls import reverse

from core.models import House
from reports.services import build_report, month_bounds


class ReportBoundsTests(TestCase):
    def test_month_bounds(self):
        start, end = month_bounds("2026-02")

        self.assertEqual(start.isoformat(), "2026-02-01")
        self.assertEqual(end.isoformat(), "2026-02-28")

    def test_invalid_month_falls_back_to_current(self):
        start, end = month_bounds("не дата")

        self.assertEqual(start.day, 1)
        self.assertEqual(start.month, end.month)


class ReportBuildTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")

    def test_empty_report(self):
        report = build_report(self.house, *month_bounds("2026-11"))

        self.assertEqual(report["tickets"]["created"], 0)
        self.assertEqual(report["defects"]["open_now"], 0)
        self.assertEqual(report["readings"]["share"], 0)

    def test_url_requires_staff(self):
        response = self.client.get(reverse("desk_report"))
        self.assertEqual(response.status_code, 302)
