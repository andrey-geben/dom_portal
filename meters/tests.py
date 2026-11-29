from datetime import date

from django.test import TestCase

from core.models import House, Premise
from meters.models import Meter, Reading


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
        self.assertEqual(meter.verification_state, "в порядке")

    def test_reading_unique_per_period(self):
        meter = Meter.objects.create(premise=self.premise, kind=Meter.Kind.COLD_WATER, serial="HVS-2")
        period = date(2026, 11, 1)
        Reading.objects.create(meter=meter, period=period, value=10)
        with self.assertRaises(Exception):
            Reading.objects.create(meter=meter, period=period, value=11)
