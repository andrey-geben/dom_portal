from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from core.models import House, Premise
from tickets.models import Ticket


class TicketTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)

    def test_number_is_generated(self):
        ticket = Ticket.objects.create(house=self.house, premise=self.premise, title="Протечка")
        self.assertTrue(ticket.number.endswith(f"{ticket.pk:04d}"))
        self.assertTrue(ticket.number.startswith(str(timezone.now().year)))

    def test_due_depends_on_priority(self):
        urgent = Ticket.objects.create(
            house=self.house, premise=self.premise, title="Авария", priority=Ticket.Priority.URGENT
        )
        low = Ticket.objects.create(
            house=self.house, premise=self.premise, title="Лампа", priority=Ticket.Priority.LOW
        )

        self.assertLess(urgent.due_at - timezone.now(), timedelta(hours=5))
        self.assertGreater(low.due_at - timezone.now(), timedelta(days=6))

    def test_overdue_only_for_open(self):
        ticket = Ticket.objects.create(house=self.house, premise=self.premise, title="Течь")
        ticket.due_at = timezone.now() - timedelta(hours=1)
        ticket.save()

        self.assertTrue(ticket.is_overdue)

        ticket.status = Ticket.Status.DONE
        ticket.closed_at = timezone.now()
        ticket.save()
        self.assertFalse(ticket.is_overdue)
