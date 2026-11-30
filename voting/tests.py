"""Тесты модуля ОСС."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import House, Ownership, Person, Premise
from voting.models import AgendaItem, Meeting, Vote


class VotingTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=60)

        self.owner_user = get_user_model().objects.create_user(username="+79000000401")
        self.owner = Person.objects.create(
            full_name="Собственников С. С.", phone="+7 900 000-04-01",
            phone_normalized="+79000000401", user=self.owner_user, esia_id="11122233344",
        )
        Ownership.objects.create(premise=self.premise, person=self.owner, share=1, is_verified=True)

        self.staff = get_user_model().objects.create_user(
            username="oss_staff", password="x", is_staff=True
        )
        self.meeting = Meeting.objects.create(
            house=self.house, title="Выбор совета дома", status=Meeting.Status.OPEN,
            opens_at=timezone.now() - timedelta(days=1),
            closes_at=timezone.now() + timedelta(days=5),
            protocol_number="", protocol_date=None,
        )
        self.item = AgendaItem.objects.create(meeting=self.meeting, order=1, title="Утвердить совет дома")

    def test_remote_requires_verified_ownership(self):
        Ownership.objects.filter(person=self.owner).update(is_verified=False)
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        self.assertFalse(self.meeting.votes.exists())

    def test_video_meeting_shows_link(self):
        self.meeting.form = Meeting.Form.VIDEO
        self.meeting.video_url = "https://telemost.yandex.ru/j/123"
        self.meeting.video_note = "Подключение в 19:00"
        self.meeting.save()

        self.client.force_login(self.owner_user)
        response = self.client.get(reverse("my_vote", args=[self.meeting.pk]))

        self.assertContains(response, "Видеоконференция")
        self.assertContains(response, "telemost.yandex.ru")

    def test_owner_votes(self):
        self.client.force_login(self.owner_user)
        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        vote = self.meeting.votes.get()
        self.assertEqual(vote.choice, Vote.Choice.FOR)
        self.assertEqual(float(vote.area), 60.0)
        self.assertEqual(vote.method, "ЕСИА")

    def test_vote_can_be_changed(self):
        self.client.force_login(self.owner_user)
        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})
        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "against"})

        self.assertEqual(self.meeting.votes.count(), 1)
        self.assertEqual(self.meeting.votes.get().choice, Vote.Choice.AGAINST)

    def test_non_owner_cannot_vote(self):
        stranger = get_user_model().objects.create_user(username="+79000000402")
        Person.objects.create(full_name="Не собственник", phone="+7 900 000-04-02", user=stranger)
        self.client.force_login(stranger)

        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        self.assertFalse(self.meeting.votes.exists())

    def test_vote_requires_esia(self):
        self.owner.esia_id = ""
        self.owner.save()
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        self.assertFalse(self.meeting.votes.exists())

    def test_closed_meeting_blocks_vote(self):
        self.meeting.status = Meeting.Status.CLOSED
        self.meeting.save()
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        self.assertFalse(self.meeting.votes.exists())

    def test_results_and_protocol(self):
        Vote.objects.create(meeting=self.meeting, item=self.item, person=self.owner,
                            choice=Vote.Choice.FOR, area=60)
        self.assertEqual(self.item.decision, "принято")

        self.client.force_login(self.staff)
        pdf = self.client.get(reverse("meeting_protocol_pdf", args=[self.meeting.pk]))
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))

        registry = self.client.get(reverse("meeting_registry_pdf", args=[self.meeting.pk]))
        self.assertEqual(registry.status_code, 200)
        self.assertTrue(registry.content.startswith(b"%PDF"))

    def test_open_and_close_flow(self):
        self.client.force_login(self.staff)
        draft = Meeting.objects.create(house=self.house, title="Черновик")
        AgendaItem.objects.create(meeting=draft, order=1, title="Вопрос")

        self.client.post(reverse("desk_meeting_open", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Meeting.Status.OPEN)
        self.assertIsNotNone(draft.closes_at)

        self.client.post(reverse("desk_meeting_close", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Meeting.Status.CLOSED)
        self.assertTrue(draft.protocol_number)

    def test_expired_verification_blocks_vote(self):
        from datetime import timedelta as td

        Ownership.objects.filter(person=self.owner).update(
            is_verified=True, verified_until=timezone.localdate() - td(days=1)
        )
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_vote", args=[self.meeting.pk]), {f"item_{self.item.pk}": "for"})

        self.assertFalse(self.meeting.votes.exists())

    def test_attendance_marked_once(self):
        from voting.models import MeetingAttendance

        self.meeting.form = Meeting.Form.VIDEO
        self.meeting.video_url = "https://telemost.yandex.ru/j/1"
        self.meeting.save()
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_meeting_join", args=[self.meeting.pk]))
        self.client.post(reverse("my_meeting_join", args=[self.meeting.pk]))

        self.assertEqual(MeetingAttendance.objects.filter(meeting=self.meeting).count(), 1)

    def test_attendance_requires_video_code(self):
        from voting.models import MeetingAttendance

        self.meeting.form = Meeting.Form.VIDEO
        self.meeting.video_url = "https://telemost.yandex.ru/j/1"
        self.meeting.video_code = "4821"
        self.meeting.save()
        self.client.force_login(self.owner_user)

        self.client.post(reverse("my_meeting_join", args=[self.meeting.pk]), {"code": "0000"})
        self.assertFalse(MeetingAttendance.objects.filter(meeting=self.meeting).exists())

        self.client.post(reverse("my_meeting_join", args=[self.meeting.pk]), {"code": "4821"})
        attendance = MeetingAttendance.objects.get(meeting=self.meeting)
        self.assertTrue(attendance.confirmed)


class GisMeetingImportTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="gis_oss", is_staff=True)

    def payload(self):
        return {
            "meetings": [{
                "external_id": "GIS-OSS-42",
                "title": "Собрание по ГИС ЖКХ",
                "form": "absentee",
                "initiator": "Администрация",
                "opens_at": "2026-12-01T10:00:00+05:00",
                "closes_at": "2026-12-15T20:00:00+05:00",
                "items": [
                    {"order": 1, "title": "Утвердить отчёт"},
                    {"order": 2, "title": "Выбрать совет дома"},
                ],
            }]
        }

    def test_import_creates_and_updates(self):
        import json
        import tempfile

        from django.core.management import call_command

        path = tempfile.mktemp(suffix=".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.payload(), handle, ensure_ascii=False)

        call_command("gis_import_meetings", "--file", path, verbosity=0)
        meeting = Meeting.objects.get(external_id="GIS-OSS-42")
        self.assertEqual(meeting.source, Meeting.Source.GIS)
        self.assertEqual(meeting.items.count(), 2)

        call_command("gis_import_meetings", "--file", path, verbosity=0)
        self.assertEqual(Meeting.objects.filter(external_id="GIS-OSS-42").count(), 1)
        self.assertEqual(meeting.items.count(), 2)

    def test_ballots_pdf(self):
        self.client.force_login(self.staff)
        meeting = Meeting.objects.create(house=self.house, title="Бюллетени", status=Meeting.Status.OPEN)
        AgendaItem.objects.create(meeting=meeting, order=1, title="Вопрос")

        response = self.client.get(reverse("meeting_ballots_pdf", args=[meeting.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))


class GisSyncTests(TestCase):
    def setUp(self):
        from giszhkh.models import GisSettings

        self.house = House.objects.create(address="ул. Садовая, 52")
        settings = GisSettings.get()
        settings.is_enabled = True
        settings.mock_mode = True
        settings.save()

    def _write(self, payload):
        import json
        import tempfile

        path = tempfile.mktemp(suffix=".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
        return path

    def test_import_deduplicates_without_external_id(self):
        from django.core.management import call_command

        payload = {"meetings": [{
            "title": "Собрание без номера ГИС",
            "form": "absentee",
            "opens_at": "2026-12-01T10:00:00+05:00",
            "items": [{"order": 1, "title": "Вопрос"}],
        }]}
        path = self._write(payload)
        call_command("gis_import_meetings", "--file", path, verbosity=0)
        call_command("gis_import_meetings", "--file", path, verbosity=0)

        self.assertEqual(Meeting.objects.filter(title="Собрание без номера ГИС").count(), 1)

    def test_import_stores_external_results(self):
        from django.core.management import call_command

        payload = {"meetings": [{
            "external_id": "GIS-R-1",
            "title": "Итоги из ГИС",
            "form": "absentee",
            "opens_at": "2026-12-01T10:00:00+05:00",
            "items": [{"order": 1, "title": "Вопрос"}],
            "results": {"quorum_percent": 61.5, "items": [{"order": 1, "for": 10}]},
        }]}
        call_command("gis_import_meetings", "--file", self._write(payload), verbosity=0)

        meeting = Meeting.objects.get(external_id="GIS-R-1")
        self.assertEqual(meeting.external_results["quorum_percent"], 61.5)

    def test_export_is_idempotent(self):
        from django.core.management import call_command
        from giszhkh.models import GisMessage

        meeting = Meeting.objects.create(
            house=self.house, title="Своё собрание", form=Meeting.Form.ABSENTEE,
            status=Meeting.Status.OPEN, opens_at=timezone.now(),
        )
        AgendaItem.objects.create(meeting=meeting, order=1, title="Вопрос")

        call_command("gis_export_meetings", verbosity=0)
        call_command("gis_export_meetings", verbosity=0)

        self.assertEqual(GisMessage.objects.filter(kind=GisMessage.Kind.MEETING).count(), 1)
        meeting.refresh_from_db()
        self.assertEqual(meeting.export_status, "sent")


class MaxPlatformTests(TestCase):
    def setUp(self):
        from core.models import PortalSettings

        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="1", area=60)
        self.staff = get_user_model().objects.create_user(username="max_staff", is_staff=True)
        self.user = get_user_model().objects.create_user(username="+79000000901")
        self.person = Person.objects.create(
            full_name="Максимов М. М.", phone="+7 900 000-09-01",
            phone_normalized="+79000000901", user=self.user, max_user_id=555000111,
        )
        Ownership.objects.create(premise=self.premise, person=self.person, is_verified=True)
        self.meeting = Meeting.objects.create(
            house=self.house, title="Собрание в МАКС", form=Meeting.Form.VIDEO,
            status=Meeting.Status.OPEN, video_url="https://max.ru/join/abc", video_code="4821",
        )
        AgendaItem.objects.create(meeting=self.meeting, order=1, title="Вопрос")
        settings = PortalSettings.get()
        settings.max_bot_enabled = True
        settings.max_mock_mode = True
        settings.save()

    def test_default_platform_is_max(self):
        self.assertEqual(self.meeting.platform, Meeting.Platform.MAX)

    def test_notify_sends_to_max_users(self):
        from core.models import MaxMessage

        self.client.force_login(self.staff)
        self.client.post(reverse("meeting_notify_max", args=[self.meeting.pk]))

        record = MaxMessage.objects.get(person=self.person)
        self.assertEqual(record.status, MaxMessage.Status.SENT)
        self.assertIn("Собрание собственников", record.text)
        self.assertIn("4821", record.text)

    def test_other_platform_requires_manual_invite(self):
        from core.models import MaxMessage

        self.meeting.platform = Meeting.Platform.OTHER
        self.meeting.platform_name = "Контур.Толк"
        self.meeting.save()
        self.client.force_login(self.staff)
        self.client.post(reverse("meeting_notify_max", args=[self.meeting.pk]))

        self.assertFalse(MaxMessage.objects.exists())
