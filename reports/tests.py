from django.test import TestCase
from django.urls import reverse

from core.models import House, Person, Premise
from reports.services import build_report, month_bounds
from tickets.models import Ticket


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


class PublicReportTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52", management="ТСЖ «На садовой»")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.person = Person.objects.create(full_name="Секретов С. С.", phone="+7 900 000-00-11")
        Ticket.objects.create(
            house=self.house, premise=self.premise, author=self.person, title="Течёт кран"
        )

    def test_public_page_opens_without_login(self):
        response = self.client.get(reverse("public_report"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Отчёт о работе дома")
        self.assertContains(response, "ул. Садовая, 52")

    def test_public_page_hides_personal_data(self):
        response = self.client.get(reverse("public_report"))

        self.assertNotContains(response, "Секретов")
        self.assertNotContains(response, "+7 900")
