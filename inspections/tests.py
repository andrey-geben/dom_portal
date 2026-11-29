from datetime import date, timedelta

from django.test import TestCase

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
