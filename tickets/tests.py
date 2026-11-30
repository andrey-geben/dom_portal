from datetime import timedelta
from io import BytesIO
from pathlib import Path
import shutil

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from core.models import House, Ownership, Person, Premise
from tickets.models import Ticket, TicketPhoto
from tickets.services import month_stats

TEST_MEDIA = Path(settings.BASE_DIR) / "test-media"


def make_photo(name: str = "photo.jpg") -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (40, 30), (180, 40, 40)).save(buffer, "JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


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


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TicketSubmitTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.other_premise = Premise.objects.create(house=self.house, number="2", area=45)
        self.user = get_user_model().objects.create_user(username="+79000000007")
        self.person = Person.objects.create(full_name="Зайцев З. З.", phone="+7 900 000-00-07", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.staff = get_user_model().objects.create_user(
            username="staff_t", password="x", is_staff=True, email="staff@example.ru"
        )

    def test_requires_login(self):
        response = self.client.get(reverse("my_tickets"))
        self.assertEqual(response.status_code, 302)

    def test_resident_creates_ticket(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create_ticket"),
            {
                "premise": self.premise.pk,
                "category": Ticket.Category.PLUMBING,
                "title": "Капает кран",
                "description": "На кухне, со вчерашнего вечера.",
            },
        )

        self.assertRedirects(response, reverse("my_tickets"))
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.author, self.person)
        self.assertEqual(ticket.house, self.house)
        self.assertEqual(ticket.status, Ticket.Status.NEW)
        self.assertIsNotNone(ticket.due_at)
        self.assertTrue(ticket.number)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("staff@example.ru", mail.outbox[0].to)

    def test_foreign_premise_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create_ticket"),
            {
                "premise": self.other_premise.pk,
                "category": Ticket.Category.OTHER,
                "title": "Чужая квартира",
                "description": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Ticket.objects.count(), 0)

    def test_my_tickets_lists_only_own(self):
        foreign = Ticket.objects.create(house=self.house, premise=self.other_premise, title="Чужая заявка")
        own = Ticket.objects.create(house=self.house, premise=self.premise, author=self.person, title="Моя заявка")
        self.client.force_login(self.user)

        response = self.client.get(reverse("my_tickets"))

        self.assertContains(response, own.number)
        self.assertNotContains(response, foreign.number)


class DeskTicketTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.staff = get_user_model().objects.create_user(
            username="staff_desk", password="x", is_staff=True, first_name="Пётр"
        )
        self.ticket = Ticket.objects.create(
            house=self.house, premise=self.premise, title="Течёт кран", category=Ticket.Category.PLUMBING
        )

    def test_requires_staff(self):
        self.assertEqual(self.client.get(reverse("desk_tickets")).status_code, 302)
        self.assertEqual(self.client.get(reverse("desk_ticket", args=[self.ticket.pk])).status_code, 302)

    def test_close_requires_resolution(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_ticket", args=[self.ticket.pk]),
            {"action": "save", "status": Ticket.Status.DONE, "assigned_to": "Слесарь", "resolution": ""},
        )

        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.NEW)

    def test_close_with_resolution(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_ticket", args=[self.ticket.pk]),
            {
                "action": "save",
                "status": Ticket.Status.DONE,
                "assigned_to": "Слесарь УК",
                "resolution": "Заменён сифон.",
            },
        )

        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.DONE)
        self.assertEqual(self.ticket.resolution, "Заменён сифон.")
        self.assertIsNotNone(self.ticket.closed_at)
        self.assertEqual(self.ticket.assigned_to, "Слесарь УК")

    def test_take_sets_assignee(self):
        self.client.force_login(self.staff)

        self.client.post(reverse("desk_ticket", args=[self.ticket.pk]), {"action": "take"})

        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.ACCEPTED)
        self.assertEqual(self.ticket.assigned_to, "Пётр")

    def test_overdue_filter(self):
        overdue = Ticket.objects.create(house=self.house, premise=self.premise, title="Просроченная")
        overdue.due_at = timezone.now() - timedelta(hours=2)
        overdue.save()
        self.client.force_login(self.staff)

        response = self.client.get(reverse("desk_tickets"), {"overdue": "1", "status": "open"})

        self.assertContains(response, overdue.number)
        self.assertNotContains(response, self.ticket.number)


@override_settings(MEDIA_ROOT=TEST_MEDIA)
class TicketPhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.user = get_user_model().objects.create_user(username="+79000000008")
        self.person = Person.objects.create(full_name="Морозов М. М.", phone="+7 900 000-00-08", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)
        self.staff = get_user_model().objects.create_user(
            username="staff_photo", password="x", is_staff=True
        )

    def test_resident_attaches_photo_on_create(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("create_ticket"),
            {
                "premise": self.premise.pk,
                "category": Ticket.Category.PLUMBING,
                "title": "Капает кран",
                "description": "На кухне",
                "photo": make_photo(),
            },
        )

        ticket = Ticket.objects.get()
        self.assertEqual(ticket.photos.count(), 1)
        self.assertEqual(ticket.photos.first().kind, TicketPhoto.Kind.BEFORE)

    def test_staff_adds_and_removes_photo(self):
        ticket = Ticket.objects.create(house=self.house, premise=self.premise, title="Течь")
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_ticket", args=[ticket.pk]),
            {"action": "add_photo", "kind": "after", "caption": "Устранено", "image": make_photo()},
        )

        photo = TicketPhoto.objects.get(ticket=ticket)
        self.assertEqual(photo.kind, TicketPhoto.Kind.AFTER)
        self.assertEqual(photo.caption, "Устранено")

        self.client.post(
            reverse("desk_ticket", args=[ticket.pk]),
            {"action": "delete_photo", "photo": photo.pk},
        )

        self.assertEqual(TicketPhoto.objects.count(), 0)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TicketNotifyTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)
        self.author = Person.objects.create(
            full_name="Волков В. В.", phone="+7 900 000-00-09", email="resident@example.ru"
        )
        self.ticket = Ticket.objects.create(
            house=self.house, premise=self.premise, author=self.author, title="Течёт кран"
        )
        self.staff = get_user_model().objects.create_user(username="staff_notify", password="x", is_staff=True)

    def test_close_notifies_author(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_ticket", args=[self.ticket.pk]),
            {"action": "save", "status": Ticket.Status.DONE, "resolution": "Кран заменён."},
        )

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("resident@example.ru", message.to)
        self.assertIn(self.ticket.number, message.subject)
        self.assertIn("Выполнена", message.body)

    def test_no_mail_without_status_change(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_ticket", args=[self.ticket.pk]),
            {"action": "save", "status": Ticket.Status.NEW, "assigned_to": "Слесарь"},
        )

        self.assertEqual(len(mail.outbox), 0)

    def test_month_stats_counts(self):
        stats = month_stats()

        self.assertGreaterEqual(stats["created"], 1)
        self.assertEqual(stats["open"], 1)
        self.assertIsNone(stats["avg_hours"])


class TicketJournalTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(
            username="journal_staff", password="x", is_staff=True
        )

    def test_journal_page_and_pdf(self):
        self.client.force_login(self.staff)

        page = self.client.get(reverse("desk_ticket_journal"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Журнал заявок АДС")

        pdf = self.client.get(reverse("desk_ticket_journal"), {"format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
