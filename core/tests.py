from django.test import TestCase
from django.urls import reverse

from core.models import House, Premise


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
