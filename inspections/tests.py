from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import House
from inspections.models import Defect, Element, Inspection, InspectionItem
from inspections.services import (
    CHECKLIST,
    build_checklist,
    claim_defect,
    mark_defect_fixed,
    plan_year,
    send_inspection_reminders,
    upcoming_inspections,
    verify_defect,
)


class ChecklistTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.inspection = Inspection.objects.create(house=self.house, kind=Inspection.Kind.AUTUMN)

    def test_checklist_built_once(self):
        total = sum(len(questions) for questions in CHECKLIST.values())

        created = build_checklist(self.inspection)
        again = build_checklist(self.inspection)

        self.assertEqual(created, total)
        self.assertEqual(again, 0)
        self.assertEqual(self.inspection.items.count(), total)

    def test_progress(self):
        build_checklist(self.inspection)
        first = self.inspection.items.first()
        first.result = InspectionItem.Result.OK
        first.save()

        progress = self.inspection.progress

        self.assertEqual(progress["total"], self.inspection.items.count())
        self.assertEqual(progress["checked"], 1)
        self.assertGreater(progress["percent"], 0)


class InspectionTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")

    def test_overdue_only_for_unfinished(self):
        inspection = Inspection.objects.create(
            house=self.house,
            planned_date=date.today() - timedelta(days=3),
        )
        self.assertTrue(inspection.is_overdue)

        inspection.status = Inspection.Status.DONE
        inspection.save()
        self.assertFalse(inspection.is_overdue)


class DefectTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")

    def test_open_statuses(self):
        defect = Defect.objects.create(
            house=self.house,
            element=Element.ROOF,
            title="Протечка кровли",
        )
        self.assertTrue(defect.is_open)

        defect.status = Defect.Status.VERIFIED
        defect.save()
        self.assertFalse(defect.is_open)

    def test_defaults(self):
        defect = Defect.objects.create(house=self.house, element=Element.FACADE, title="Трещина")

        self.assertEqual(defect.status, Defect.Status.FOUND)
        self.assertEqual(defect.severity, Defect.Severity.MEDIUM)
        self.assertEqual(defect.found_at, date.today())


class InspectionViewTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="insp_staff", password="x", is_staff=True)
        self.inspection = Inspection.objects.create(house=self.house, kind=Inspection.Kind.PARTIAL)
        build_checklist(self.inspection)

    def test_requires_staff(self):
        self.assertEqual(self.client.get(reverse("desk_inspections")).status_code, 302)
        self.assertEqual(
            self.client.get(reverse("desk_inspection", args=[self.inspection.pk])).status_code, 302
        )

    def test_list_renders(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("desk_inspections"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Осмотры дома")

    def test_save_results(self):
        item = self.inspection.items.first()
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_inspection", args=[self.inspection.pk]),
            {f"result_{item.id}": "ok", f"comment_{item.id}": "без замечаний", "action": "save"},
        )

        item.refresh_from_db()
        self.assertEqual(item.result, InspectionItem.Result.OK)
        self.assertEqual(item.comment, "без замечаний")

    def test_finish_blocked_with_pending(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_inspection", args=[self.inspection.pk]), {"action": "finish"}
        )

        self.inspection.refresh_from_db()
        self.assertEqual(self.inspection.status, Inspection.Status.PLANNED)

    def test_finish_when_all_checked(self):
        data = {f"result_{item.id}": "ok" for item in self.inspection.items.all()}
        data["action"] = "finish"
        self.client.force_login(self.staff)

        self.client.post(reverse("desk_inspection", args=[self.inspection.pk]), data)

        self.inspection.refresh_from_db()
        self.assertEqual(self.inspection.status, Inspection.Status.DONE)
        self.assertEqual(self.inspection.fact_date, date.today())

    def test_defect_from_item(self):
        item = self.inspection.items.first()
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_inspection", args=[self.inspection.pk]), {"defect_item": item.id}
        )

        defect = Defect.objects.get()
        self.assertEqual(defect.element, item.element)
        self.assertEqual(defect.title, item.question)
        item.refresh_from_db()
        self.assertEqual(item.result, InspectionItem.Result.DEFECT)

    def test_act_requires_staff(self):
        response = self.client.get(reverse("inspection_act", args=[self.inspection.pk]))
        self.assertEqual(response.status_code, 302)

    def test_act_renders_items_and_defects(self):
        item = self.inspection.items.first()
        Defect.objects.create(
            house=self.house,
            inspection=self.inspection,
            element=item.element,
            title="Трещина в кровле",
        )
        self.client.force_login(self.staff)

        response = self.client.get(reverse("inspection_act", args=[self.inspection.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "АКТ ОСМОТРА")
        self.assertContains(response, item.question)
        self.assertContains(response, "Трещина в кровле")


class DefectWorkflowTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.defect = Defect.objects.create(
            house=self.house, element=Element.ROOF, title="Протечка кровли"
        )
        self.staff = get_user_model().objects.create_user(username="defect_staff", password="x", is_staff=True)

    def test_full_cycle(self):
        claim_defect(self.defect, "УК «Квартал-НТ»")
        self.assertEqual(self.defect.status, Defect.Status.CLAIMED)
        self.assertEqual(self.defect.contractor, "УК «Квартал-НТ»")
        self.assertIsNotNone(self.defect.claimed_at)

        mark_defect_fixed(self.defect)
        self.assertEqual(self.defect.status, Defect.Status.FIXED)
        self.assertIsNotNone(self.defect.fixed_at)

        verify_defect(self.defect)
        self.assertEqual(self.defect.status, Defect.Status.VERIFIED)

    def test_wrong_order_rejected(self):
        with self.assertRaises(ValueError):
            verify_defect(self.defect)

        claim_defect(self.defect, "УК")
        with self.assertRaises(ValueError):
            claim_defect(self.defect, "УК")

    def test_card_transition_via_post(self):
        self.client.force_login(self.staff)

        self.client.post(
            reverse("desk_defect", args=[self.defect.pk]),
            {"action": "claim", "contractor": "УК «Квартал-НТ»"},
        )

        self.defect.refresh_from_db()
        self.assertEqual(self.defect.status, Defect.Status.CLAIMED)

    def test_list_requires_staff(self):
        self.assertEqual(self.client.get(reverse("desk_defects")).status_code, 302)
        self.assertEqual(self.client.get(reverse("desk_defect", args=[self.defect.pk])).status_code, 302)


class AnnualPlanTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="plan_staff", password="x", is_staff=True)

    def test_plan_created_once(self):
        created = plan_year(self.house, 2027)
        again = plan_year(self.house, 2027)

        self.assertEqual(len(created), 6)
        self.assertEqual(again, [])
        self.assertEqual(Inspection.objects.filter(planned_date__year=2027).count(), 6)
        self.assertTrue(all(item.items.exists() for item in created))

    def test_upcoming_includes_overdue(self):
        plan_year(self.house, 2027)
        overdue = Inspection.objects.filter(planned_date__year=2027).first()
        overdue.planned_date = date.today() - timedelta(days=2)
        overdue.save(update_fields=["planned_date"])

        upcoming = list(upcoming_inspections(days=30))

        self.assertIn(overdue, upcoming)

    def test_plan_button(self):
        self.client.force_login(self.staff)
        year = date.today().year + 1

        response = self.client.post(reverse("desk_inspections"), {"action": "plan"})

        self.assertRedirects(response, reverse("desk_inspections"))
        self.assertEqual(Inspection.objects.filter(planned_date__year=year).count(), 6)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InspectionReminderTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(
            username="rem_staff", password="x", is_staff=True, email="staff@example.ru"
        )
        self.inspection = Inspection.objects.create(
            house=self.house,
            planned_date=date.today() + timedelta(days=10),
        )

    def test_reminder_sent_once_per_week(self):
        first = send_inspection_reminders()
        second = send_inspection_reminders()

        self.assertEqual(first["sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(second["sent"], 0)
        self.assertEqual(second["skipped"], 1)
