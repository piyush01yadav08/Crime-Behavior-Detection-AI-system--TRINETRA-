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


if __name__ == "__main__":
    unittest.main()
