import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import django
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

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from ai_engine.detection.weapon_detector import WeaponDetector
from surveillance.services.training_service import ModelTrainingService


def _build_zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


class TrainingServiceAndAPITest(unittest.TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_training_status_endpoint_schema(self):
        res = self.client.get("/api/v1/stream/ai/training/status")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        for key in ("environment", "dataset", "models", "weaponDetector", "job"):
            self.assertIn(key, data)
        self.assertIn("cudaAvailable", data["environment"])
        self.assertIn("ready", data["dataset"])
        self.assertIn("customModelLoaded", data["weaponDetector"])
        self.assertIn("state", data["job"])

    def test_start_refuses_when_dataset_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = ModelTrainingService(
                root_dir=PROJECT_ROOT,
                dataset_dir=Path(tmp) / "ds",
                models_dir=Path(tmp) / "models",
            )
            ok, msg, code = svc.start_training({"epochs": 5, "imgsz": 640, "batch": 8})
            self.assertFalse(ok)
            self.assertEqual(code, 400)
            self.assertIn("empty", msg.lower())

    def test_import_roboflow_zip_normalizes_layout_and_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "datasets" / "firearms"
            models_dir = Path(tmp) / "models"
            svc = ModelTrainingService(root_dir=PROJECT_ROOT, dataset_dir=ds_dir, models_dir=models_dir)

            raw_zip = _build_zip({
                "export-v1/train/images/a.jpg": b"fake-jpeg-train",
                "export-v1/train/labels/a.txt": b"0 0.5 0.5 0.2 0.2\n",
                "export-v1/valid/images/b.png": b"fake-png-val",
                "export-v1/valid/labels/b.txt": b"1 0.5 0.5 0.3 0.3\n",
                "export-v1/data.yaml": b"nc: 2\nnames:\n  0: pistol\n  1: rifle\n",
            })
            upload = SimpleUploadedFile("firearms.zip", raw_zip, content_type="application/zip")
            ok, payload, code = svc.import_dataset_zip(upload)
            self.assertTrue(ok, payload)
            self.assertEqual(code, 200)
            self.assertTrue(payload["dataset"]["ready"])
            self.assertEqual(payload["dataset"]["trainImages"], 1)
            self.assertEqual(payload["dataset"]["valImages"], 1)
            self.assertEqual(payload["dataset"]["classes"], ["pistol", "rifle"])
            self.assertTrue((ds_dir / "dataset_uploaded.yaml").is_file())

            # Validation guards work once dataset is ready
            ok_bad, _, code_bad = svc.start_training({"baseModel": "evil.pt"})
            self.assertFalse(ok_bad)
            self.assertEqual(code_bad, 400)

            ok_ep, _, code_ep = svc.start_training({"epochs": 9999})
            self.assertFalse(ok_ep)
            self.assertEqual(code_ep, 400)

    def test_import_zip_rejects_path_traversal_and_non_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = ModelTrainingService(
                root_dir=PROJECT_ROOT,
                dataset_dir=Path(tmp) / "ds",
                models_dir=Path(tmp) / "models",
            )
            bad_ext = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
            ok, _, code = svc.import_dataset_zip(bad_ext)
            self.assertFalse(ok)
            self.assertEqual(code, 400)

            traversal_zip = _build_zip({"../escape/train/images/a.jpg": b"nope"})
            bad_zip = SimpleUploadedFile("bad.zip", traversal_zip, content_type="application/zip")
            ok, payload, code = svc.import_dataset_zip(bad_zip)
            self.assertFalse(ok)
            self.assertEqual(code, 400)
            self.assertIn("unsafe", payload["error"].lower())

    def test_import_weights_rejects_wrong_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = ModelTrainingService(
                root_dir=PROJECT_ROOT,
                dataset_dir=Path(tmp) / "ds",
                models_dir=Path(tmp) / "models",
            )
            bad = SimpleUploadedFile("model.bin", b"123", content_type="application/octet-stream")
            ok, _, code = svc.import_weights_file(bad)
            self.assertFalse(ok)
            self.assertEqual(code, 400)

    def test_stop_when_idle_returns_400(self):
        res = self.client.post("/api/v1/stream/ai/training/stop", {}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_weapon_detector_reload_to_coco_only(self):
        det = WeaponDetector(model_path="")
        info = det.reload(model_path="", conf_thresh=0.6)
        self.assertEqual(info["status"], "coco_only")
        self.assertEqual(info["confidenceThreshold"], 0.6)
        self.assertEqual(info["customClasses"], [])

    @override_settings(REQUIRE_AUTH=True)
    def test_mutating_training_endpoints_require_staff_when_auth_enabled(self):
        User = get_user_model()
        viewer, _ = User.objects.get_or_create(
            username="viewer_train_test",
            defaults={"is_staff": False, "is_superuser": False},
        )
        token, _ = Token.objects.get_or_create(user=viewer)
        self.addCleanup(viewer.delete)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

        with patch("surveillance.views.training_service.start_training") as mock_start:
            res = client.post("/api/v1/stream/ai/training/start", {"epochs": 1}, format="json")
            self.assertEqual(res.status_code, 403)
            mock_start.assert_not_called()

        res_reload = client.post("/api/v1/stream/ai/training/reload-weapon-model", {}, format="json")
        self.assertEqual(res_reload.status_code, 403)


if __name__ == "__main__":
    unittest.main()
