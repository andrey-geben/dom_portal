from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import House, Ownership, Person, Premise
from video.models import Camera
from video.vhs import VhsError, cameras_for, fetch_streams

STREAMS = [
    {"path": "yard-1", "camera_id": 1, "camera_name": "Двор", "webrtc_url": "http://127.0.0.1:8889/yard-1/"},
    {"path": "hall-7", "camera_id": 2, "camera_name": "Холл 7", "webrtc_url": "http://127.0.0.1:8889/hall-7/"},
]


class VhsClientTests(TestCase):
    @override_settings(VHS_STREAMER_URL="", VHS_API_KEY="")
    def test_not_configured(self):
        with self.assertRaises(VhsError):
            fetch_streams()

    @override_settings(VHS_STREAMER_URL="http://127.0.0.1:8100", VHS_API_KEY="key")
    def test_unreachable_streamer(self):
        with patch("video.vhs.requests.get", side_effect=__import__("requests").RequestException("boom")):
            with self.assertRaises(VhsError):
                fetch_streams()


class CameraPageTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="cam_staff", password="x", is_staff=True)

    def test_requires_staff(self):
        self.assertEqual(self.client.get(reverse("desk_cameras")).status_code, 302)

    def test_import_creates_cameras(self):
        self.client.force_login(self.staff)

        with patch("video.views.fetch_streams", return_value=STREAMS):
            self.client.post(reverse("desk_cameras"), {"action": "import"})

        self.assertEqual(Camera.objects.count(), 2)
        self.assertTrue(Camera.objects.filter(stream_path="yard-1", name="Двор").exists())

    def test_import_is_idempotent(self):
        self.client.force_login(self.staff)

        with patch("video.views.fetch_streams", return_value=STREAMS):
            self.client.post(reverse("desk_cameras"), {"action": "import"})
            self.client.post(reverse("desk_cameras"), {"action": "import"})

        self.assertEqual(Camera.objects.count(), 2)

    def test_vhs_error_is_shown(self):
        self.client.force_login(self.staff)

        with patch("video.views.fetch_streams", side_effect=VhsError("VHS-Streamer недоступен")):
            response = self.client.get(reverse("desk_cameras"))

        self.assertContains(response, "VHS-Streamer недоступен")


@override_settings(VHS_SSO_SECRET="shared-secret")
class SsoCookieTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="+79000000012")
        Person.objects.create(full_name="Смирнов С. С.", phone="+7 900 000-00-12", user=self.user)

    def test_login_sets_vhs_sso_cookie(self):
        from itsdangerous import URLSafeTimedSerializer

        response = self.client.post(reverse("login"), {"phone": "+7 900 000-00-12"})

        cookie = response.cookies["vhs_sso"].value
        data = URLSafeTimedSerializer("shared-secret", salt="vhs-sso").loads(cookie)
        self.assertEqual(data["username"], "+79000000012")
        self.assertEqual(data["role"], "viewer")


class ResidentCameraAccessTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.premise = Premise.objects.create(house=self.house, number="40", floor=4, area=40)
        self.user = get_user_model().objects.create_user(username="+79000000013")
        self.person = Person.objects.create(full_name="Четвёртов Ч. Ч.", phone="+7 900 000-00-13", user=self.user)
        Ownership.objects.create(premise=self.premise, person=self.person)

        Camera.objects.create(name="Холл 4", place=Camera.Place.LIFT_HALL, floor=4, stream_path="hall-4")
        Camera.objects.create(name="Холл 7", place=Camera.Place.LIFT_HALL, floor=7, stream_path="hall-7")
        Camera.objects.create(name="Вход", place=Camera.Place.ENTRANCE, floor=1, stream_path="entrance-1")
        Camera.objects.create(name="Парковка", place=Camera.Place.PARKING, stream_path="parking-1")
        Camera.objects.create(name="Двор", place=Camera.Place.YARD, stream_path="yard-1")
        Camera.objects.create(name="Подвал", place=Camera.Place.BASEMENT, stream_path="basement-1")
        Camera.objects.create(name="Лифт", place=Camera.Place.LIFT, stream_path="lift-1")
        self.staff = get_user_model().objects.create_user(username="cam_boss", password="x", is_staff=True)

    def test_resident_sees_own_floor_ground_and_parking(self):
        names = set(cameras_for(self.user).values_list("name", flat=True))

        self.assertEqual(names, {"Холл 4", "Вход", "Парковка"})

    def test_staff_sees_everything(self):
        names = set(cameras_for(self.staff).values_list("name", flat=True))

        self.assertIn("Холл 7", names)
        self.assertIn("Двор", names)
        self.assertEqual(len(names), 7)

    def test_page_requires_login(self):
        self.assertEqual(self.client.get(reverse("my_cameras")).status_code, 302)

    @override_settings(VHS_STREAMER_URL="", VHS_API_KEY="")
    def test_page_renders_without_vhs(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("my_cameras"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Холл 4")
        self.assertNotContains(response, "Холл 7")
        self.assertContains(response, "Видео сейчас недоступно")

    @override_settings(VHS_STREAMER_URL="", VHS_API_KEY="", VHS_SECURITY_URL="")
    def test_no_archive_link_without_security(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("my_cameras"))

        self.assertNotContains(response, "Журнал и архив")


class DirectCameraTests(TestCase):
    def setUp(self):
        self.house = House.objects.create(address="ул. Садовая, 52")
        self.staff = get_user_model().objects.create_user(username="cam_admin", password="x", is_staff=True, is_superuser=True)

    def test_direct_camera_flags(self):
        camera = Camera.objects.create(
            name="IP вход",
            stream_type=Camera.StreamType.MJPEG,
            source_url="http://192.168.1.50/video",
        )

        self.assertTrue(camera.is_direct)
        self.assertTrue(camera.is_browser_playable)
        self.assertEqual(camera.watch_url, "http://192.168.1.50/video")

    def test_rtsp_not_browser_playable(self):
        camera = Camera.objects.create(
            name="IP RTSP",
            stream_type=Camera.StreamType.RTSP,
            source_url="rtsp://192.168.1.51/stream",
        )

        self.assertTrue(camera.is_direct)
        self.assertFalse(camera.is_browser_playable)

    def test_direct_camera_on_desk_page(self):
        Camera.objects.create(
            name="IP вход",
            stream_type=Camera.StreamType.MJPEG,
            source_url="http://192.168.1.50/video",
        )
        self.client.force_login(self.staff)

        with patch("video.views.fetch_streams", side_effect=__import__("video.vhs", fromlist=["VhsError"]).VhsError("нет VHS")):
            response = self.client.get(reverse("desk_cameras"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "http://192.168.1.50/video")
        self.assertContains(response, 'data-camera-kind="mjpeg"')

    def test_admin_action_syncs_with_streamer(self):
        camera = Camera.objects.create(name="Старая", stream_path="/old")
        self.client.force_login(self.staff)

        with patch("video.vhs.fetch_streams", return_value=[
            {"path": "/cam-1", "camera_id": 1, "camera_name": "Камера 1"},
        ]):
            self.client.post(
                reverse("admin:video_camera_changelist"),
                {"action": "sync_with_streamer", "_selected_action": [camera.pk]},
                follow=True,
            )

        self.assertTrue(Camera.objects.filter(stream_path="/cam-1").exists())

    def test_admin_action_reports_vhs_error(self):
        camera = Camera.objects.create(name="Старая", stream_path="/old")
        self.client.force_login(self.staff)

        from video.vhs import VhsError

        with patch("video.vhs.fetch_streams", side_effect=VhsError("VHS недоступен")):
            response = self.client.post(
                reverse("admin:video_camera_changelist"),
                {"action": "sync_with_streamer", "_selected_action": [camera.pk]},
                follow=True,
            )

        self.assertContains(response, "VHS недоступен")


class VhsStandaloneTests(TestCase):
    def test_public_url_rewrites_host_keeping_auth(self):
        from video.vhs import _public_url

        result = _public_url(
            "http://admin:token@127.0.0.1:8889/1_s1/",
            "https://vhs.example.ru",
        )

        self.assertEqual(result, "https://admin:token@vhs.example.ru/1_s1/")

    def test_public_url_empty_keeps_source(self):
        from video.vhs import _public_url

        self.assertEqual(_public_url("http://127.0.0.1:8889/1_s1/", ""), "http://127.0.0.1:8889/1_s1/")

    @patch("video.vhs.requests.get")
    def test_verify_ssl_flag_is_used(self, mocked_get):
        from core.models import House, VhsConnection
        from video.vhs import fetch_streams

        house = House.objects.create(address="ул. Садовая, 52")
        VhsConnection.objects.create(
            house=house,
            is_enabled=True,
            streamer_url="https://vhs.example.ru",
            api_key="key",
            verify_ssl=False,
        )
        mocked_get.return_value = Mock(status_code=200, json=lambda: {"streams": []})

        fetch_streams(house=house)

        self.assertFalse(mocked_get.call_args.kwargs["verify"])

    @patch("video.vhs.requests.get")
    def test_streams_rewritten_to_public_base(self, mocked_get):
        from core.models import House, VhsConnection
        from video.vhs import fetch_streams

        house = House.objects.create(address="ул. Садовая, 52")
        VhsConnection.objects.create(
            house=house,
            is_enabled=True,
            streamer_url="https://vhs.example.ru",
            public_stream_base="https://video.example.ru",
            api_key="key",
        )
        mocked_get.return_value = Mock(
            status_code=200,
            json=lambda: {"streams": [{"path": "/1", "webrtc_url": "http://127.0.0.1:8889/1/"}]},
        )

        streams = fetch_streams(house=house)

        self.assertEqual(streams[0]["webrtc_url"], "https://video.example.ru/1/")
