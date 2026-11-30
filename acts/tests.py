"""Тесты актов выполненных работ и подписания ПЭП."""
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import House, Person, Premise
from .models import Act, ActItem, ActSignature, Agreement


class ActFlowTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=40)

        self.staff = get_user_model().objects.create_user(
            username="act_staff", password="x", is_staff=True
        )
        self.resident_user = get_user_model().objects.create_user(username="+79000000081")
        self.resident = Person.objects.create(
            full_name="Представитель П. П.",
            phone="+7 900 000-00-81",
            user=self.resident_user,
            role=Person.Role.CHAIRMAN,
        )

        self.act = Act.objects.create(
            house=self.house,
            number="1/2026",
            period=date(2026, 9, 1),
            contractor_name="ТСЖ «На садовой»",
            representative=self.resident,
        )
        ActItem.objects.create(act=self.act, order=1, title="Промывка системы", unit="м", quantity=10, price=100)

    def agreement(self, ready=True):
        return Agreement.objects.create(
            house=self.house,
            number="1" if ready else "",
            signed_on=date(2026, 8, 20) if ready else None,
            representative=self.resident,
            is_active=ready,
        )

    def test_send_requires_agreement(self):
        self.client.force_login(self.staff)

        self.client.post(reverse("desk_act_send", args=[self.act.pk]))

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.DRAFT)

    def test_send_issues_code_and_moves_to_signing(self):
        self.agreement()
        self.client.force_login(self.staff)

        self.client.post(reverse("desk_act_send", args=[self.act.pk]))

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.SIGNING)
        self.assertTrue(self.act.sign_code_hash)
        self.assertTrue(self.act.sign_code_sent_at)

    def test_sign_with_code(self):
        self.agreement()
        self.client.force_login(self.staff)
        self.client.post(reverse("desk_act_send", args=[self.act.pk]))
        self.act.refresh_from_db()

        code = "123456"
        self.act.issue_sign_code()
        # выпускаем новый код и знаем его
        from hashlib import sha256

        self.act.sign_code_hash = sha256(code.encode()).hexdigest()
        self.act.save(update_fields=["sign_code_hash"])

        self.client.force_login(self.resident_user)
        self.client.post(reverse("my_act_sign", args=[self.act.pk]), {"code": code})

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.SIGNED)
        self.assertTrue(self.act.document_hash)
        signature = ActSignature.objects.get(act=self.act, role=ActSignature.Role.REPRESENTATIVE)
        self.assertEqual(signature.document_hash, self.act.document_hash)

    def test_wrong_code_rejected(self):
        self.agreement()
        self.act.status = Act.Status.SIGNING
        self.act.issue_sign_code()
        self.act.save(update_fields=["status"])

        self.client.force_login(self.resident_user)
        self.client.post(reverse("my_act_sign", args=[self.act.pk]), {"code": "000000"})

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.SIGNING)
        self.assertFalse(ActSignature.objects.exists())

    def test_document_hash_depends_on_items(self):
        before = self.act.content_hash()
        ActItem.objects.create(act=self.act, order=2, title="Ремонт", unit="шт", quantity=1, price=500)
        self.assertNotEqual(before, self.act.content_hash())

    def test_print_available_to_representative_only(self):
        self.client.force_login(self.resident_user)
        response = self.client.get(reverse("act_print", args=[self.act.pk]))
        self.assertEqual(response.status_code, 200)

        stranger = get_user_model().objects.create_user(username="+79000000082")
        Person.objects.create(full_name="Посторонний", phone="+7 900 000-00-82", user=stranger)
        self.client.force_login(stranger)
        response = self.client.get(reverse("act_print", args=[self.act.pk]))
        self.assertEqual(response.status_code, 403)

    def test_desk_requires_staff(self):
        plain = get_user_model().objects.create_user(username="+79000000083")
        Person.objects.create(full_name="Простой житель", phone="+7 900 000-00-83", user=plain)
        self.client.force_login(plain)

        response = self.client.get(reverse("desk_acts"))

        self.assertEqual(response.status_code, 302)
