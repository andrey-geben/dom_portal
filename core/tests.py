from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import House, Ownership, Person, Premise
from meters.models import Meter, Reading


class HomePageTests(TestCase):
    def test_home_renders_without_house(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Дом · Портал")

    def test_home_shows_house_stats(self):
        house = House.objects.create(address="ул. Садовая, 52")
        Premise.objects.create(house=house, number="1", floor=1, area=40)
        Premise.objects.create(house=house, number="2", floor=1, area=55)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "ул. Садовая, 52")
        self.assertEqual(response.context["apartments"], 2)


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
