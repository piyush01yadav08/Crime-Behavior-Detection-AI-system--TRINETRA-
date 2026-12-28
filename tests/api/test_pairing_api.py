import os
import sys
import unittest
from pathlib import Path

import cv2
import django
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.test_settings")
django.setup()

from rest_framework.test import APIClient
from surveillance.services.qr_svg import make_qr_matrix


def _make_jpeg() -> bytes:
    img = np.zeros((180, 320, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 30), (140, 160), (0, 220, 120), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


class CameraPairingAPITest(unittest.TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_qr_svg_decodes_cleanly_with_opencv(self):
        url = "https://trinetra.example.com/pair/917263"
        matrix = make_qr_matrix(url)
        size = len(matrix)
        scale, border = 10, 4
        img = np.full(((size + border * 2) * scale, (size + border * 2) * scale), 255, dtype=np.uint8)
        for r in range(size):
            for c in range(size):
                if matrix[r][c]:
                    img[(r + border) * scale:(r + border + 1) * scale, (c + border) * scale:(c + border + 1) * scale] = 0
        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.GaussianBlur(img, (3, 3), 0))
        self.assertEqual(decoded, url)

    @override_settings(REQUIRE_AUTH=True)
    def test_pairing_full_lifecycle_and_scoped_token_security(self):
        # Create via admin-authorized pairing service directly or with auth disabled for create
        from surveillance.services.pairing_service import pairing_service
        created = pairing_service.create_request(
            camera_id="CAM-09",
            device_label="Counter Phone",
            requester_name="Shop Monitor",
        )
        code = created["code"]
        self.assertEqual(len(code), 6)
        self.assertEqual(created["status"], "pending")
        self.assertNotIn("ingestToken", created)

        # Public detail endpoint never exposes ingest token
        det = self.client.get(f"/api/v1/stream/pairing/{code}")
        self.assertEqual(det.status_code, 200)
        self.assertNotIn("ingestToken", det.json())

        # QR SVG endpoint serves image/svg+xml
        qr_res = self.client.get(f"/api/v1/stream/pairing/{code}/qr?origin=https://shop.example.com")
        self.assertEqual(qr_res.status_code, 200)
        self.assertIn("image/svg+xml", qr_res["Content-Type"])
        self.assertIn("<svg", qr_res.content.decode("utf-8"))

        # Accept -> returns scoped ingest token
        acc = self.client.post(f"/api/v1/stream/pairing/{code}/accept", {"deviceName": "Android"}, format="json")
        self.assertEqual(acc.status_code, 200)
        ingest_token = acc.json()["ingestToken"]
        self.assertTrue(len(ingest_token) >= 20)

        jpeg = _make_jpeg()

        # Wrong camera ID with valid token MUST be rejected (401)
        bad_cam = self.client.post(
            "/api/v1/stream/ingest",
            {"camera_id": "CAM-02", "frame": SimpleUploadedFile("f.jpg", jpeg, content_type="image/jpeg")},
            format="multipart",
            HTTP_X_PAIRING_TOKEN=ingest_token,
        )
        self.assertEqual(bad_cam.status_code, 401)

        # Matching camera ID succeeds even though REQUIRE_AUTH=True
        ok_ing = self.client.post(
            "/api/v1/stream/ingest",
            {"camera_id": "CAM-09", "frame": SimpleUploadedFile("f.jpg", jpeg, content_type="image/jpeg")},
            format="multipart",
            HTTP_X_PAIRING_TOKEN=ingest_token,
        )
        self.assertEqual(ok_ing.status_code, 200)
        status_now = self.client.get(f"/api/v1/stream/pairing/{code}").json()
        self.assertEqual(status_now["status"], "streaming")
        self.assertEqual(status_now["framesReceived"], 1)

        # Wrong token on stop is rejected (403)
        bad_stop = self.client.post(
            f"/api/v1/stream/pairing/{code}/stop",
            {"ingestToken": "wrong-token"},
            format="json",
        )
        self.assertEqual(bad_stop.status_code, 403)

        # Valid stop revokes token immediately
        good_stop = self.client.post(
            f"/api/v1/stream/pairing/{code}/stop",
            {"ingestToken": ingest_token},
            format="json",
        )
        self.assertEqual(good_stop.status_code, 200)
        after_stop = self.client.post(
            "/api/v1/stream/ingest",
            {"camera_id": "CAM-09", "frame": SimpleUploadedFile("f.jpg", jpeg, content_type="image/jpeg")},
            format="multipart",
            HTTP_X_PAIRING_TOKEN=ingest_token,
        )
        self.assertEqual(after_stop.status_code, 401)

    def test_decline_blocks_subsequent_accept(self):
        cr = self.client.post(
            "/api/v1/stream/pairing/create",
            {"cameraId": "CAM-03", "deviceLabel": "Other PC"},
            format="json",
        )
        self.assertEqual(cr.status_code, 201)
        code = cr.json()["code"]
        self.assertIn("<svg", cr.json()["qrSvg"])

        dec = self.client.post(f"/api/v1/stream/pairing/{code}/decline", {}, format="json")
        self.assertEqual(dec.status_code, 200)
        self.assertEqual(dec.json()["status"], "declined")

        re_acc = self.client.post(f"/api/v1/stream/pairing/{code}/accept", {}, format="json")
        self.assertEqual(re_acc.status_code, 409)


if __name__ == "__main__":
    unittest.main()
