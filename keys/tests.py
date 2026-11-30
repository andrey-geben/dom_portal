from django.test import TestCase

# Create your tests here.

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import House
from keys.models import Key, KeyIssue, StoragePlace


class KeysTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="keys_staff", password="x", is_staff=True)
        self.storage = StoragePlace.objects.create(house=self.house, name="Сейф ТСЖ", is_locked=True)
        self.key = Key.objects.create(
            house=self.house, code="К-01", title="Подъезд 1", kind=Key.Kind.ENTRANCE,
            copies=2, storage_place=self.storage,
        )
        self.resident = get_user_model().objects.create_user(username="+79000000601")

    def test_issue_and_return_flow(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("desk_key_issue", args=[self.key.pk]), {
            "issued_to": "Иванов И. И.", "purpose": "Осмотр кровли",
            "planned_return_at": (timezone.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        })

        self.key.refresh_from_db()
        self.assertEqual(self.key.status, Key.Status.ISSUED)
        issue = self.key.issues.get()
        self.assertTrue(issue.is_open)

        self.client.post(reverse("desk_key_return", args=[self.key.pk]), {"comment": "вернул"})

        self.key.refresh_from_db()
        self.assertEqual(self.key.status, Key.Status.STORAGE)
        issue.refresh_from_db()
        self.assertFalse(issue.is_open)

    def test_issued_key_cannot_be_issued_again(self):
        self.client.force_login(self.staff)
        KeyIssue.objects.create(key=self.key, issued_to="Первый", issued_by=self.staff)
        self.key.status = Key.Status.ISSUED
        self.key.save()

        self.client.post(reverse("desk_key_issue", args=[self.key.pk]), {"issued_to": "Второй"})

        self.assertEqual(self.key.issues.count(), 1)

    def test_overdue_detection(self):
        issue = KeyIssue.objects.create(
            key=self.key, issued_to="Петров П. П.",
            planned_return_at=timezone.now() - timedelta(days=2),
        )
        self.assertTrue(issue.is_overdue)

    def test_journal_pdf(self):
        KeyIssue.objects.create(key=self.key, issued_to="Сидоров С. С.", issued_by=self.staff)
        self.client.force_login(self.staff)

        page = self.client.get(reverse("key_journal"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Журнал учёта ключей")

        pdf = self.client.get(reverse("key_journal"), {"format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_desk_requires_staff(self):
        self.client.force_login(self.resident)
        response = self.client.get(reverse("desk_keys"))
        self.assertEqual(response.status_code, 302)
