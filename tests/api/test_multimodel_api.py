import os
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import django
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.test_settings")
django.setup()

from rest_framework.test import APIClient


class MultiModelAPITest(unittest.TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_capabilities_endpoint(self):
        res = self.client.get("/api/v1/stream/ai/capabilities")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data["matrix"]), 20)
        self.assertIn("models", data)
        self.assertIn("config", data)

    def test_config_get_and_preset_update(self):
        res = self.client.get("/api/v1/stream/ai/config")
        self.assertEqual(res.status_code, 200)
        original = res.json()["preset"]

        upd = self.client.post(
            "/api/v1/stream/ai/config",
            {"preset": "lite", "modules": {"crowd_analysis": True}},
            format="json",
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["preset"], "lite")
        self.assertTrue(upd.json()["motionGating"])

        # Restore original preset
        self.client.post("/api/v1/stream/ai/config", {"preset": original}, format="json")

    def test_analyze_uploaded_image_and_reject_bad_ext(self):
        img = np.zeros((240, 320, 3), dtype=np.uint8)
        cv2.rectangle(img, (40, 40), (140, 180), (0, 200, 100), -1)
        ok, buf = cv2.imencode(".jpg", img)
        self.assertTrue(ok)

        upload = SimpleUploadedFile("scene.jpg", buf.tobytes(), content_type="image/jpeg")
        res = self.client.post("/api/v1/stream/ai/analyze-media", {"file": upload}, format="multipart")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["mediaType"], "image")
        self.assertEqual(data["framesAnalyzed"], 1)
        self.assertTrue(len(data["previewImageBase64"]) > 20)

        bad = SimpleUploadedFile("evil.exe", b"nope", content_type="application/octet-stream")
        res_bad = self.client.post("/api/v1/stream/ai/analyze-media", {"file": bad}, format="multipart")
        self.assertEqual(res_bad.status_code, 400)

    def test_analyze_uploaded_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "clip.avi"
            writer = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (320, 240))
            for i in range(6):
                frame = np.zeros((240, 320, 3), dtype=np.uint8)
                cv2.rectangle(frame, (20 + i * 20, 60), (80 + i * 20, 180), (255, 255, 255), -1)
                writer.write(frame)
            writer.release()

            raw = vpath.read_bytes()
            upload = SimpleUploadedFile("clip.avi", raw, content_type="video/x-msvideo")
            res = self.client.post(
                "/api/v1/stream/ai/analyze-media",
                {"file": upload, "maxFrames": "4"},
                format="multipart",
            )
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["mediaType"], "video")
            self.assertGreaterEqual(data["framesAnalyzed"], 1)
            self.assertIn("summary", data)

    def test_loitering_disabled_by_default_and_configurable(self):
        from alerts.models import Alert, SystemSetting
        from surveillance.services.ai_engine_service import ai_engine_service

        SystemSetting.objects.filter(key="loiteringSettings").delete()
        ai_engine_service.apply_loitering_settings(enabled=False, time_threshold=30.0, distance_threshold=60.0, persist=False)

        get_res = self.client.get("/api/v1/stream/ai/loitering/settings")
        self.assertEqual(get_res.status_code, 200)
        self.assertFalse(get_res.json()["enabled"])

        # Hard safety guard: no loitering alert persisted when disabled
        before_count = Alert.objects.filter(behavior="Loitering Pattern Confirmed").count()
        ai_engine_service._handle_loitering_alert({"track_id": 999, "dwell_time": 15.0}, camera_id="CAM-02")
        after_count = Alert.objects.filter(behavior="Loitering Pattern Confirmed").count()
        self.assertEqual(before_count, after_count)

        # Invalid thresholds rejected with 400
        bad = self.client.post("/api/v1/stream/ai/loitering/settings", {"timeThreshold": 0}, format="json")
        self.assertEqual(bad.status_code, 400)
        bad2 = self.client.post("/api/v1/stream/ai/loitering/settings", {"timeThreshold": "abc"}, format="json")
        self.assertEqual(bad2.status_code, 400)

        # User enables & sets custom time threshold -> persists to DB & propagates to context
        upd = self.client.post(
            "/api/v1/stream/ai/loitering/settings",
            {"enabled": True, "timeThreshold": 45, "distanceThreshold": 80},
            format="json",
        )
        self.assertEqual(upd.status_code, 200)
        self.assertTrue(upd.json()["enabled"])
        self.assertEqual(upd.json()["timeThreshold"], 45.0)
        self.assertEqual(ai_engine_service.get_context("CAM-02").loitering_detector.time_threshold, 45.0)
        row = SystemSetting.objects.get(key="loiteringSettings")
        self.assertEqual(row.value["timeThreshold"], 45.0)
        self.assertTrue(row.value["enabled"])

        # Reset back to safe disabled default
        self.client.post(
            "/api/v1/stream/ai/loitering/settings",
            {"enabled": False, "timeThreshold": 30, "distanceThreshold": 60},
            format="json",
        )

    def test_all_behavior_alert_toggles(self):
        from alerts.models import Alert, SystemSetting
        from surveillance.services.ai_engine_service import ai_engine_service

        SystemSetting.objects.filter(key="alertToggles").delete()
        ai_engine_service.apply_alert_toggles(
            {
                "weapon": True, "fight": True, "crowd_panic": True, "restricted_area": True,
                "aggression": True, "fall": True, "pursuit": True, "running": True, "loitering": False,
            },
            persist=False,
        )

        get_res = self.client.get("/api/v1/stream/ai/alert-toggles")
        self.assertEqual(get_res.status_code, 200)
        data = get_res.json()
        self.assertEqual(len(data["definitions"]), 9)
        self.assertFalse(data["toggles"]["loitering"])
        self.assertTrue(data["toggles"]["running"])

        # Turn OFF running & restricted_area
        upd = self.client.post(
            "/api/v1/stream/ai/alert-toggles",
            {"toggles": {"running": False, "restricted_area": False, "loitering": True}},
            format="json",
        )
        self.assertEqual(upd.status_code, 200)
        self.assertFalse(upd.json()["toggles"]["running"])
        self.assertFalse(upd.json()["toggles"]["restricted_area"])
        # Syncs loitering flag cleanly
        ls = self.client.get("/api/v1/stream/ai/loitering/settings").json()
        self.assertTrue(ls["enabled"])

        # Hard suppression inside _persist_alert
        before_run = Alert.objects.filter(behavior="Running / Sprinting Detected").count()
        before_zone = Alert.objects.filter(behavior="Restricted Area Violation").count()
        ai_engine_service._handle_behavior_alert({"behavior": "Running / Sprinting Detected", "personId": "TRK-1"})
        ai_engine_service._handle_breach_alert({"track_id": 1, "zone_name": "Zone A"})
        self.assertEqual(Alert.objects.filter(behavior="Running / Sprinting Detected").count(), before_run)
        self.assertEqual(Alert.objects.filter(behavior="Restricted Area Violation").count(), before_zone)

        # Persisted in DB
        self.assertFalse(SystemSetting.objects.get(key="alertToggles").value["running"])

        # Re-enable defaults (keeping loitering OFF)
        self.client.post(
            "/api/v1/stream/ai/alert-toggles",
            {"toggles": {"running": True, "restricted_area": True, "loitering": False}},
            format="json",
        )


if __name__ == "__main__":
    unittest.main()
