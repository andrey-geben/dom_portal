from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import House
from inspections.models import Defect, Element, Inspection, InspectionItem
from inspections.services import CHECKLIST, build_checklist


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
