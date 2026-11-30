"""Тесты актов выполненных работ и подписания ПЭП."""
from datetime import date
import os
import shutil
import unittest
import tempfile

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from pathlib import Path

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


class ActExtrasTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff_user = get_user_model().objects.create_user(
            username="act_staff2", password="x", is_staff=True, email="staff@example.ru"
        )
        self.rep_user = get_user_model().objects.create_user(username="+79000000091")
        self.representative = Person.objects.create(
            full_name="Подписант П. П.",
            phone="+7 900 000-00-91",
            email="rep@example.ru",
            user=self.rep_user,
            role=Person.Role.CHAIRMAN,
        )
        self.act = Act.objects.create(
            house=self.house,
            number="2/2026",
            period=date(2026, 9, 1),
            contractor_name="ТСЖ",
            representative=self.representative,
        )
        ActItem.objects.create(act=self.act, order=1, title="Работа", unit="шт", quantity=1, price=100)
        Agreement.objects.create(
            house=self.house,
            number="1",
            signed_on=date(2026, 8, 20),
            representative=self.representative,
            is_active=True,
        )
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def test_send_notifies_representative_and_staff(self):
        self.client.force_login(self.staff_user)
        self.client.post(reverse("desk_act_send", args=[self.act.pk]))

        recipients = [addr for message in mail.outbox for addr in message.to]
        self.assertIn("rep@example.ru", recipients)
        self.assertIn("staff@example.ru", recipients)

    def test_signing_builds_pdf_and_notifies(self):
        self.client.force_login(self.staff_user)
        self.client.post(reverse("desk_act_send", args=[self.act.pk]))
        self.act.refresh_from_db()
        self.act.status = Act.Status.SIGNING
        self.act.sign_code_hash = ""
        self.act.save(update_fields=["status", "sign_code_hash"])
        code = self.act.issue_sign_code()

        self.client.force_login(self.rep_user)
        self.client.post(reverse("my_act_sign", args=[self.act.pk]), {"code": code})

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.SIGNED)
        self.assertTrue(self.act.pdf)
        self.assertTrue(Path(self.act.pdf.path).exists())
        self.assertTrue(Path(self.act.pdf.path).read_bytes().startswith(b"%PDF"))
        self.assertTrue(any("подписан" in m.subject.lower() for m in mail.outbox))

    def test_import_defects_adds_items(self):
        from inspections.models import Defect

        Defect.objects.create(
            house=self.house,
            element="roof",
            title="Замена участка кровли",
            status=Defect.Status.FIXED,
            fixed_at=date(2026, 9, 10),
        )
        self.client.force_login(self.staff_user)

        self.client.post(reverse("desk_act_import_defects", args=[self.act.pk]))

        self.assertEqual(self.act.items.count(), 2)
        imported = self.act.items.exclude(defect=None).first()
        self.assertEqual(imported.title, "Замена участка кровли")
        self.assertEqual(imported.unit, "шт")

    def test_contractor_signature_with_certificate(self):
        self.client.force_login(self.staff_user)

        self.client.post(
            reverse("desk_act_sign_contractor", args=[self.act.pk]),
            {"certificate": "00A1B2C3"},
        )

        signature = ActSignature.objects.get(act=self.act, role=ActSignature.Role.CONTRACTOR)
        self.assertEqual(signature.method, ActSignature.Method.UKEP)
        self.assertEqual(signature.certificate, "00A1B2C3")
        self.act.refresh_from_db()
        self.assertTrue(self.act.pdf)


class ActDeadlineTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="dl_staff", password="x", is_staff=True)
        self.rep_user = get_user_model().objects.create_user(username="+79000000111")
        self.rep = Person.objects.create(
            full_name="Отказов О. О.", phone="+7 900 000-01-11", user=self.rep_user,
            role=Person.Role.CHAIRMAN,
        )
        self.act = Act.objects.create(
            house=self.house, number="9/2026", period=date(2026, 9, 1),
            contractor_name="ТСЖ", representative=self.rep, status=Act.Status.SIGNING,
        )
        ActItem.objects.create(act=self.act, order=1, title="Работа", unit="шт", quantity=1, price=10)
        Agreement.objects.create(
            house=self.house, number="1", signed_on=date(2026, 8, 1),
            representative=self.rep, is_active=True,
        )

    def test_reject_requires_reason_and_sets_status(self):
        self.client.force_login(self.rep_user)

        self.client.post(reverse("my_act_reject", args=[self.act.pk]), {"reason": ""})
        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.SIGNING)

        self.client.post(reverse("my_act_reject", args=[self.act.pk]), {"reason": "Не выполнена промывка"})
        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.REJECTED)
        self.assertEqual(self.act.rejection_reason, "Не выполнена промывка")
        self.assertTrue(self.act.rejected_at)

    def test_expired_act_is_auto_accepted(self):
        from datetime import timedelta
        from django.utils import timezone

        self.act.deadline = timezone.localdate() - timedelta(days=1)
        self.act.save(update_fields=["deadline"])

        self.client.force_login(self.staff)
        self.client.get(reverse("desk_acts"))

        self.act.refresh_from_db()
        self.assertEqual(self.act.status, Act.Status.EXPIRED)
        self.assertTrue(self.act.document_hash)

    def test_reject_by_stranger_is_404(self):
        stranger = get_user_model().objects.create_user(username="+79000000112")
        Person.objects.create(full_name="Чужой", phone="+7 900 000-01-12", user=stranger)
        self.client.force_login(stranger)

        response = self.client.post(reverse("my_act_reject", args=[self.act.pk]), {"reason": "нет"})

        self.assertEqual(response.status_code, 404)


class CmsSignatureTests(TestCase):
    """Проверка CMS-подписи на реальном openssl (если он есть в системе)."""

    OPENSSL = r"C:\Program Files\Git\usr\bin\openssl.exe"

    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="cms_staff", password="x", is_staff=True)
        self.act = Act.objects.create(
            house=self.house, number="7/2026", period=date(2026, 9, 1),
            contractor_name="ТСЖ", status=Act.Status.SIGNING,
        )
        ActItem.objects.create(act=self.act, order=1, title="Работа", unit="шт", quantity=1, price=100)
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def make_cms(self, document: bytes):
        import subprocess

        work = tempfile.mkdtemp()
        doc = os.path.join(work, "doc.pdf")
        key = os.path.join(work, "key.pem")
        cert = os.path.join(work, "cert.pem")
        sig = os.path.join(work, "sig.der")
        with open(doc, "wb") as handle:
            handle.write(document)

        subprocess.run(
            [self.OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
             "-keyout", key, "-out", cert, "-subj", "/CN=Test Signer/O=Portal"],
            check=True, capture_output=True,
        )
        subprocess.run(
            [self.OPENSSL, "cms", "-sign", "-binary", "-in", doc, "-signer", cert,
             "-inkey", key, "-outform", "DER", "-out", sig],
            check=True, capture_output=True,
        )
        with open(sig, "rb") as handle:
            data = handle.read()
        shutil.rmtree(work, ignore_errors=True)
        return data

    @unittest.skipUnless(os.path.exists(OPENSSL), "openssl не найден")
    def test_valid_cms_is_verified(self):
        self.client.force_login(self.staff)
        self.client.get(reverse("desk_act", args=[self.act.pk]))
        self.act.refresh_from_db()
        with self.act.pdf.open("rb") as handle:
            document = handle.read()

        signature_data = self.make_cms(document)
        upload = SimpleUploadedFile("sig.der", signature_data, content_type="application/pkcs7-mime")

        self.client.post(
            reverse("desk_act_upload_signature", args=[self.act.pk]),
            {"cms": upload, "method": "ukep"},
            follow=True,
        )

        signature = ActSignature.objects.filter(act=self.act, cms_file__gt="").first()
        self.assertIsNotNone(signature)
        self.assertTrue(signature.verified)
        self.assertIn("Test Signer", signature.certificate_subject)
        self.assertEqual(signature.method, ActSignature.Method.UKEP)

    @unittest.skipUnless(os.path.exists(OPENSSL), "openssl не найден")
    def test_signature_for_other_document_rejected(self):
        self.client.force_login(self.staff)
        self.client.get(reverse("desk_act", args=[self.act.pk]))

        signature_data = self.make_cms(b"another document")
        upload = SimpleUploadedFile("sig.der", signature_data, content_type="application/pkcs7-mime")

        self.client.post(
            reverse("desk_act_upload_signature", args=[self.act.pk]),
            {"cms": upload, "method": "ukep"},
            follow=True,
        )

        self.assertFalse(ActSignature.objects.filter(act=self.act, cms_file__gt="").exists())

    def test_garbage_file_rejected(self):
        self.client.force_login(self.staff)
        self.client.get(reverse("desk_act", args=[self.act.pk]))
        upload = SimpleUploadedFile("sig.der", b"not a cms", content_type="application/octet-stream")

        self.client.post(
            reverse("desk_act_upload_signature", args=[self.act.pk]),
            {"cms": upload, "method": "ukep"},
            follow=True,
        )

        self.assertFalse(ActSignature.objects.filter(act=self.act, cms_file__gt="").exists())


class ActFormPagesTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="form_staff", is_staff=True)
        self.rep = Person.objects.create(
            full_name="Формов Ф. Ф.", phone="+7 900 000-11-01", role=Person.Role.CHAIRMAN,
        )

    def test_agreement_page_opens(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("desk_agreement"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Соглашение")

    def test_new_act_page_opens(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("desk_act_new"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Новый акт")
