import json
import os
import sys
import unittest
from pathlib import Path

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

os.environ["DJANGO_SETTINGS_MODULE"] = "trinetra_backend.test_settings"
import django
django.setup()

import numpy as np
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from channels.testing import WebsocketCommunicator
from trinetra_backend.asgi import application
from surveillance.services.ai_engine_service import AIEngineService

call_command("migrate", interactive=False, verbosity=0)
User = get_user_model()


class ProductionFeaturesTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        call_command("migrate", interactive=False, verbosity=0)

    @classmethod
    def tearDownClass(cls):
        try:
            from surveillance.services.stream_service import stream_service
            stream_service.stop()
        except Exception:
            pass
        super().tearDownClass()

    def setUp(self):
        self.client = Client()

    def test_auth_register_login_me_logout_lifecycle(self):
        # Initially no users
        status_res = self.client.get("/api/v1/auth/status/")
        self.assertEqual(status_res.status_code, 200)
        self.assertFalse(status_res.json()["hasUsers"])

        # First registered user becomes Administrator
        reg1 = self.client.post(
            "/api/v1/auth/register/",
            data=json.dumps({
                "name": "Alice Admin",
                "username": "alice_admin",
                "email": "alice@example.com",
                "password": "StrongPassword!123",
            }),
            content_type="application/json",
        )
        self.assertEqual(reg1.status_code, 201)
        data1 = reg1.json()
        self.assertTrue(data1["isFirstUser"])
        self.assertTrue(data1["user"]["isStaff"])
        admin_token = data1["token"]

        # Second registered user is standard Operator
        reg2 = self.client.post(
            "/api/v1/auth/register/",
            data=json.dumps({
                "name": "Bob Operator",
                "username": "bob_op",
                "email": "bob@example.com",
                "password": "StrongPassword!456",
            }),
            content_type="application/json",
        )
        self.assertEqual(reg2.status_code, 201)
        self.assertFalse(reg2.json()["isFirstUser"])
        self.assertFalse(reg2.json()["user"]["isStaff"])

        # /me/ requires valid token
        unauth_me = self.client.get("/api/v1/auth/me/")
        self.assertEqual(unauth_me.status_code, 401)

        auth_me = self.client.get(
            "/api/v1/auth/me/",
            HTTP_AUTHORIZATION=f"Token {admin_token}",
        )
        self.assertEqual(auth_me.status_code, 200)
        self.assertEqual(auth_me.json()["user"]["username"], "alice_admin")

        # Login by email works
        login_res = self.client.post(
            "/api/v1/auth/login/",
            data=json.dumps({"username": "bob@example.com", "password": "StrongPassword!456"}),
            content_type="application/json",
        )
        self.assertEqual(login_res.status_code, 200)
        bob_token = login_res.json()["token"]

        # Logout revokes token
        logout_res = self.client.post(
            "/api/v1/auth/logout/",
            HTTP_AUTHORIZATION=f"Token {bob_token}",
        )
        self.assertEqual(logout_res.status_code, 200)

        after_logout = self.client.get(
            "/api/v1/auth/me/",
            HTTP_AUTHORIZATION=f"Token {bob_token}",
        )
        self.assertEqual(after_logout.status_code, 401)

    def test_camera_stream_url_and_ai_enabled_fields(self):
        create_res = self.client.post(
            "/api/v1/cameras/",
            data=json.dumps({
                "id": "CAM-RTSP-01",
                "name": "North Gate RTSP",
                "location": "North Gate",
                "zone": "Perimeter",
                "streamUrl": "rtsp://camera.local:554/stream1",
                "aiEnabled": True,
            }),
            content_type="application/json",
        )
        self.assertIn(create_res.status_code, (200, 201))
        cam = create_res.json()
        self.assertEqual(cam["streamUrl"], "rtsp://camera.local:554/stream1")
        self.assertTrue(cam["hasStreamSource"])
        self.assertTrue(cam["aiEnabled"])

        patch_res = self.client.patch(
            "/api/v1/cameras/CAM-RTSP-01/",
            data=json.dumps({"aiEnabled": False, "streamUrl": ""}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertFalse(patch_res.json()["aiEnabled"])
        self.assertFalse(patch_res.json()["hasStreamSource"])

    def test_stream_token_auth_enforcement(self):
        with override_settings(REQUIRE_AUTH=True):
            denied = self.client.get("/api/v1/stream/feed/CAM-02")
            self.assertEqual(denied.status_code, 401)

            user = User.objects.create_user(username="stream_user", password="StrongPassword!789")
            from rest_framework.authtoken.models import Token
            token = Token.objects.create(user=user)

            bad_tok = self.client.get("/api/v1/stream/snapshot?token=invalid")
            self.assertEqual(bad_tok.status_code, 401)

            # Valid token passes auth check
            ok_res = self.client.get(f"/api/v1/stream/feed/CAM-02?mode=simulated&token={token.key}")
            self.assertEqual(ok_res.status_code, 200)

    def test_alert_evidence_snapshot_saved(self):
        engine = AIEngineService()
        ctx = engine.get_context("CAM-SNAP-01")
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[50:200, 100:300] = (0, 220, 255)
        with ctx.state_lock:
            ctx.latest_annotated_frame = frame

        alert_id = "TR-SNAPTEST"
        saved = engine._persist_alert({
            "id": alert_id,
            "camera": "CAM-SNAP-01",
            "behavior": "Restricted Area Violation",
            "riskScore": 80,
            "severity": "HIGH",
            "personId": "TRK-500",
            "description": "Snapshot persistence test.",
        })
        snap_url = saved.get("snapshotUrl", "")
        self.assertEqual(snap_url, f"/media/snapshots/{alert_id}.jpg")
        snap_path = Path(settings.MEDIA_ROOT) / "snapshots" / f"{alert_id}.jpg"
        self.assertTrue(snap_path.exists())
        self.assertGreater(snap_path.stat().st_size, 500)
        # Cleanup test artifact
        snap_path.unlink(missing_ok=True)

    def test_stream_url_resolution_and_snapshot_jpeg(self):
        from cameras.models import Camera
        from surveillance.services.stream_service import stream_service

        Camera.objects.update_or_create(
            id="CAM-RTSP-02",
            defaults={
                "name": "East Gate RTSP",
                "location": "East Gate",
                "zone": "Perimeter",
                "stream_url": "rtsp://example.local:554/live",
                "ai_enabled": True,
            },
        )
        self.assertEqual(
            stream_service._resolve_camera_source("CAM-RTSP-02"),
            "rtsp://example.local:554/live",
        )

        # Verify numeric webcam index string converts cleanly to int
        Camera.objects.update_or_create(
            id="CAM-USB-01",
            defaults={
                "name": "USB Cam",
                "location": "Desk",
                "zone": "Lab",
                "stream_url": "0",
                "ai_enabled": True,
            },
        )
        self.assertEqual(stream_service._resolve_camera_source("CAM-USB-01"), 0)

        # Verify /api/v1/stream/snapshot returns valid JPEG bytes (real live frame or seeded frame)
        dummy_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 32 + b"\xff\xd9"
        with stream_service._new_frame_event:
            prev_jpeg = stream_service._latest_jpeg
            if prev_jpeg is None:
                stream_service._latest_jpeg = dummy_jpeg
        try:
            snap_res = self.client.get("/api/v1/stream/snapshot")
            self.assertEqual(snap_res.status_code, 200)
            self.assertEqual(snap_res["Content-Type"], "image/jpeg")
            self.assertTrue(snap_res.content.startswith(b"\xff\xd8"))
            self.assertTrue(snap_res.content.endswith(b"\xff\xd9"))
            self.assertGreater(len(snap_res.content), 32)
        finally:
            if prev_jpeg is None:
                with stream_service._new_frame_event:
                    stream_service._latest_jpeg = prev_jpeg

        # Verify /api/health reports accurate Kalman-IoU tracker label
        health_res = self.client.get("/api/health")
        self.assertEqual(health_res.status_code, 200)
        cv_label = health_res.json()["techStack"]["computerVision"]
        self.assertIn("Kalman-IoU", cv_label)
        self.assertNotIn("DeepSORT", cv_label)

    def test_browser_camera_frame_ingest_pipeline(self):
        import cv2
        from django.core.files.uploadedfile import SimpleUploadedFile

        # Enforce auth when REQUIRE_AUTH=True
        with override_settings(REQUIRE_AUTH=True):
            unauth = self.client.post("/api/v1/stream/ingest")
            self.assertEqual(unauth.status_code, 401)

        # Reject empty payload
        empty_res = self.client.post("/api/v1/stream/ingest")
        self.assertEqual(empty_res.status_code, 400)

        # Reject invalid non-image bytes
        bad_file = SimpleUploadedFile("bad.jpg", b"not-a-jpeg", content_type="image/jpeg")
        bad_res = self.client.post("/api/v1/stream/ingest", {"frame": bad_file, "camera_id": "CAM-MOBILE-01"})
        self.assertEqual(bad_res.status_code, 400)

        # Upload a real encoded JPEG frame (simulating PC integrated or mobile browser camera)
        img = np.zeros((360, 640, 3), dtype=np.uint8)
        img[80:280, 200:440] = (40, 180, 90)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        self.assertTrue(ok)
        frame_file = SimpleUploadedFile("frame.jpg", buf.tobytes(), content_type="image/jpeg")

        res = self.client.post(
            "/api/v1/stream/ingest",
            {"frame": frame_file, "camera_id": "CAM-MOBILE-01"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["cameraId"], "CAM-MOBILE-01")
        self.assertEqual(data["active_source"], "browser_camera")
        self.assertEqual(data["width"], 640)
        self.assertEqual(data["height"], 360)

        # Verify stream mode switched to 'browser' and snapshot serves valid JPEG
        mode_res = self.client.get("/api/v1/stream/mode")
        self.assertEqual(mode_res.status_code, 200)
        self.assertEqual(mode_res.json()["mode"], "browser")
        self.assertEqual(mode_res.json()["active_source"], "browser_camera")

        snap_res = self.client.get("/api/v1/stream/snapshot")
        self.assertEqual(snap_res.status_code, 200)
        self.assertEqual(snap_res["Content-Type"], "image/jpeg")
        self.assertTrue(snap_res.content.startswith(b"\xff\xd8"))

    def test_zone_config_api_and_ai_status_weapon_info(self):
        # Create custom restricted zone via API
        create_res = self.client.post(
            "/api/v1/stream/ai/zones",
            data=json.dumps({
                "cameraId": "CAM-ZONE-API",
                "type": "zone",
                "id": "ZONE-SERVER",
                "name": "Server Rack Bay",
                "normalized": True,
                "polygon": [[0.2, 0.2], [0.5, 0.2], [0.5, 0.6], [0.2, 0.6]],
            }),
            content_type="application/json",
        )
        self.assertEqual(create_res.status_code, 201)
        zone_ids = [z["id"] for z in create_res.json()["zones"]]
        self.assertIn("ZONE-SERVER", zone_ids)

        # AI status includes weaponDetector capability info + zones
        status_res = self.client.get("/api/v1/stream/ai/status?camera_id=CAM-ZONE-API")
        self.assertEqual(status_res.status_code, 200)
        payload = status_res.json()
        self.assertIn("weaponDetector", payload)
        self.assertIn("supportedCocoClasses", payload["weaponDetector"])
        self.assertIn("zones", payload)

        # Delete custom zone via API
        del_res = self.client.delete("/api/v1/stream/ai/zones?camera_id=CAM-ZONE-API&id=ZONE-SERVER")
        self.assertEqual(del_res.status_code, 200)
        self.assertNotIn("ZONE-SERVER", [z["id"] for z in del_res.json()["zones"]])

    def test_stream_stability_anti_clobber_and_headers(self):
        import time
        from surveillance.services.stream_service import ThreadedFrameGrabber, stream_service

        # Grabber tolerates transient dark/dropped frames instead of dropping after ~0.2s
        grabber = ThreadedFrameGrabber(src=0)
        self.assertGreaterEqual(grabber._max_consecutive_unusable, 40)

        prev_mode = stream_service.mode
        prev_frame = stream_service._latest_ingested_frame
        prev_ts = stream_service._latest_ingested_ts
        try:
            # Simulate an active browser camera stream whose last frame arrived 8s ago (> old 5s timeout)
            stream_service.set_mode("browser")
            with stream_service._lock:
                stream_service._latest_ingested_frame = np.zeros((360, 640, 3), dtype=np.uint8)
                stream_service._latest_ingested_ts = time.time() - 8.0

            status = stream_service.get_camera_status()
            self.assertTrue(status["is_connected"])
            self.assertEqual(status["active_source"], "browser_camera")
            self.assertTrue(stream_service.has_fresh_browser_stream())

            # Passive ?mode=webcam must NOT clobber an active fresh browser camera stream
            res = self.client.get("/api/v1/stream/feed/CAM-02?mode=webcam")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(stream_service.mode, "browser")
            self.assertEqual(res["X-Accel-Buffering"], "no")
            self.assertIn("no-cache", res["Cache-Control"])

            # Explicit POST /stream/mode still switches when operator explicitly requests it
            switch_res = self.client.post(
                "/api/v1/stream/mode",
                data=json.dumps({"mode": "simulated"}),
                content_type="application/json",
            )
            self.assertEqual(switch_res.status_code, 200)
            self.assertEqual(stream_service.mode, "simulated")
        finally:
            stream_service.set_mode(prev_mode)
            with stream_service._lock:
                stream_service._latest_ingested_frame = prev_frame
                stream_service._latest_ingested_ts = prev_ts


class ProductionWebSocketAuthTest(unittest.IsolatedAsyncioTestCase):
    async def test_ws_rejects_unauthenticated_when_required(self):
        with override_settings(REQUIRE_AUTH=True):
            comm = WebsocketCommunicator(application, "/ws/surveillance/")
            connected, close_code = await comm.connect()
            self.assertFalse(connected)
            self.assertEqual(close_code, 4401)


if __name__ == "__main__":
    unittest.main()
