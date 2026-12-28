import os
import sys
import json
import unittest

# Ensure backend root and project root are in sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

os.environ["DJANGO_SETTINGS_MODULE"] = "trinetra_backend.test_settings"
import django
from django.conf import settings
django.setup()

isolated_test_db = str(settings.DATABASES["default"]["NAME"])

from django.core.management import call_command
call_command("migrate", interactive=False, verbosity=0)

from django.test import TestCase, Client
from cameras.models import Camera, TrackedPerson
from alerts.models import Alert, ActivityLog, SystemSetting
from analytics.models import Report
from channels.testing import WebsocketCommunicator
from trinetra_backend.asgi import application


class DjangoBackendIntegrationTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        call_command("seed_db")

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

    def test_01_health_and_db_status(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "healthy")
        self.assertIn("Django", data["service"])
        self.assertTrue(data["database"]["connected"])
        self.assertGreaterEqual(data["database"]["tables"]["cameras"], 12)

        db_res = self.client.get("/api/v1/db/status")
        self.assertEqual(db_res.status_code, 200)
        db_data = db_res.json()
        self.assertEqual(db_data["status"], "ONLINE")

    def test_02_cameras_crud_and_patch(self):
        # GET all cameras
        res = self.client.get("/api/v1/cameras/")
        self.assertEqual(res.status_code, 200)
        cams = res.json()
        self.assertGreaterEqual(len(cams), 12)

        # POST new camera
        new_cam_data = {
            "id": "CAM-50",
            "name": "Cam 50 - West Gate",
            "location": "West Gate",
            "zone": "Perimeter West",
            "status": "ONLINE",
            "resolution": "1920 x 1080",
            "fps": 30,
        }
        create_res = self.client.post(
            "/api/v1/cameras/",
            data=json.dumps(new_cam_data),
            content_type="application/json"
        )
        self.assertIn(create_res.status_code, [200, 201])

        # PATCH camera status
        patch_res = self.client.patch(
            "/api/v1/cameras/CAM-50/",
            data=json.dumps({"status": "ALERT"}),
            content_type="application/json"
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["status"], "ALERT")

    def test_03_alerts_filtering_and_patch(self):
        # GET all alerts
        res = self.client.get("/api/v1/alerts/")
        self.assertEqual(res.status_code, 200)
        alerts = res.json()
        self.assertGreaterEqual(len(alerts), 5)
        first_id = alerts[0]["id"]

        # Filter by severity
        crit_res = self.client.get("/api/v1/alerts/?severity=CRITICAL")
        self.assertEqual(crit_res.status_code, 200)
        for a in crit_res.json():
            self.assertEqual(a["severity"], "CRITICAL")

        # PATCH status transition (ACKNOWLEDGED -> RESOLVED)
        patch_res = self.client.patch(
            f"/api/v1/alerts/{first_id}/",
            data=json.dumps({"status": "RESOLVED"}),
            content_type="application/json"
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["status"], "RESOLVED")

    def test_04_system_settings_read_write(self):
        res = self.client.get("/api/v1/settings/")
        self.assertEqual(res.status_code, 200)
        settings_dict = res.json()
        self.assertTrue(
            "systemSettings" in settings_dict or "cameraSettings" in settings_dict or "aiThresholds" in settings_dict
        )

        # Update setting key
        upd_res = self.client.put(
            "/api/v1/settings/testGroup/",
            data=json.dumps({"enabled": True, "value": 99}),
            content_type="application/json"
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.json()["value"]["value"], 99)

    def test_05_analytics_endpoints(self):
        for ep in [
            "/api/v1/analytics/summary/",
            "/api/v1/analytics/alerts-over-time/",
            "/api/v1/analytics/behaviors/",
            "/api/v1/analytics/risk-levels/",
            "/api/v1/analytics/camera-incidents/",
            "/api/v1/analytics/locations/",
        ]:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200, f"Endpoint {ep} failed")

    def test_06_stream_mode_api(self):
        # Test rejection of invalid mode
        bad_res = self.client.post(
            "/api/v1/stream/mode",
            data=json.dumps({"mode": "invalid_mode_xyz"}),
            content_type="application/json",
        )
        self.assertEqual(bad_res.status_code, 400)
        self.assertIn("error", bad_res.json())

        # Test valid mode switch to simulated
        sim_res = self.client.post(
            "/api/v1/stream/mode",
            data=json.dumps({"mode": "simulated"}),
            content_type="application/json",
        )
        self.assertEqual(sim_res.status_code, 200)
        sim_data = sim_res.json()
        self.assertEqual(sim_data["mode"], "simulated")
        self.assertEqual(sim_data["status"], "success")
        self.assertIn("camera", sim_data)

        # Verify GET returns current mode
        get_res = self.client.get("/api/v1/stream/mode")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["mode"], "simulated")

        # Test mode switch back to webcam
        cam_res = self.client.post(
            "/api/v1/stream/mode",
            data=json.dumps({"mode": "webcam"}),
            content_type="application/json",
        )
        self.assertEqual(cam_res.status_code, 200)
        self.assertEqual(cam_res.json()["mode"], "webcam")

    def test_07_live_stream_endpoint(self):
        # 1. Mode switch to simulated for deterministic test pipeline
        self.client.post(
            "/api/v1/stream/mode",
            data=json.dumps({"mode": "simulated"}),
            content_type="application/json",
        )
        # 2. Verify live feed endpoint returns 200 with multipart/x-mixed-replace
        res = self.client.get("/api/v1/stream/feed/CAM-02")
        self.assertEqual(res.status_code, 200)
        self.assertIn("multipart/x-mixed-replace", res["Content-Type"])

        # 3. Verify synchronous iterator yields valid MJPEG chunks without hanging
        stream_iter = iter(res)
        first_chunk = next(stream_iter)
        self.assertIn(b"--frame", first_chunk)
        self.assertIn(b"Content-Type: image/jpeg", first_chunk)
        self.assertGreater(len(first_chunk), 500)

    def test_08_reports_crud_and_csv_export(self):
        # 1. GET reports list
        res = self.client.get("/api/v1/analytics/reports/")
        self.assertEqual(res.status_code, 200)
        reports = res.json()
        self.assertGreaterEqual(len(reports), 1)

        # 2. POST create new report
        post_data = {
            "name": "Weekly Audit Test Report",
            "timeframe": "7d",
            "type": "AUDIT",
        }
        post_res = self.client.post(
            "/api/v1/analytics/reports/",
            data=json.dumps(post_data),
            content_type="application/json",
        )
        self.assertEqual(post_res.status_code, 201)
        new_rep = post_res.json()
        self.assertIn("id", new_rep)
        self.assertIn("title", new_rep)

        # 3. GET CSV export
        export_res = self.client.get(f"/api/v1/analytics/reports/{new_rep['id']}/export/")
        self.assertEqual(export_res.status_code, 200)
        self.assertEqual(export_res["Content-Type"], "text/csv")
        csv_text = export_res.content.decode("utf-8")
        self.assertIn("Report ID", csv_text)
        self.assertIn(new_rep["id"], csv_text)

        # 4. GET JSON export
        json_res = self.client.get(f"/api/v1/analytics/reports/{new_rep['id']}/export/?format=json")
        self.assertEqual(json_res.status_code, 200)
        self.assertEqual(json_res["Content-Type"], "application/json")
        self.assertEqual(json_res.json()["report"]["id"], new_rep["id"])

        # 5. GET real PDF export
        pdf_res = self.client.get(f"/api/v1/analytics/reports/{new_rep['id']}/export/?format=pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res["Content-Type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf_res.content)

        # 6. Unsupported format (e.g. xml) must return 400
        bad_res = self.client.get(f"/api/v1/analytics/reports/{new_rep['id']}/export/?format=xml")
        self.assertEqual(bad_res.status_code, 400)
        self.assertIn("supportedFormats", bad_res.json())

    def test_09_ai_insights_endpoint(self):
        res = self.client.get("/api/v1/analytics/insights/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("summary", data)
        self.assertIn("overallThreatLevel", data["summary"])
        self.assertIn("behaviorTrends", data)
        self.assertIn("unusualActivity", data)
        self.assertIn("cameraHealth", data)
        self.assertIn("recommendations", data)
        if data["recommendations"]:
            self.assertIn("rationale", data["recommendations"][0])

    def test_10_activity_log_api(self):
        res = self.client.get("/api/v1/activity/")
        self.assertEqual(res.status_code, 200)
        logs = res.json()
        self.assertIsInstance(logs, list)

        post_data = {
            "camera": "CAM-02",
            "eventType": "Manual Patrol Check",
            "description": "Operator inspected perimeter.",
            "riskLevel": "LOW",
            "riskScore": 10,
        }
        post_res = self.client.post(
            "/api/v1/activity/",
            data=json.dumps(post_data),
            content_type="application/json",
        )
        self.assertEqual(post_res.status_code, 201)
        created = post_res.json()
        self.assertEqual(created["eventType"], "Manual Patrol Check")

    def test_11_tracked_persons_api(self):
        res = self.client.get("/api/v1/persons/")
        self.assertEqual(res.status_code, 200)
        persons = res.json()
        self.assertGreaterEqual(len(persons), 1)

        post_data = {
            "trackingId": "TRK-999",
            "label": "Subject 999",
            "lastSeenCamera": "CAM-01",
            "status": "WATCHLIST",
            "riskLevel": "HIGH",
            "riskScore": 88,
        }
        post_res = self.client.post(
            "/api/v1/persons/",
            data=json.dumps(post_data),
            content_type="application/json",
        )
        self.assertEqual(post_res.status_code, 201)
        self.assertEqual(post_res.json()["trackingId"], "TRK-999")

        patch_res = self.client.patch(
            "/api/v1/persons/TRK-999/",
            data=json.dumps({"status": "APPREHENDED"}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["status"], "APPREHENDED")

    def test_12_settings_profile_post(self):
        post_res = self.client.post(
            "/api/v1/settings/profile",
            data=json.dumps({"name": "Security Chief", "badgeNumber": "SEC-007"}),
            content_type="application/json",
        )
        self.assertEqual(post_res.status_code, 200)
        get_res = self.client.get("/api/v1/settings/")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["profile"]["badgeNumber"], "SEC-007")

    def test_13_camera_delete_and_deactivate(self):
        # Create test camera
        self.client.post(
            "/api/v1/cameras/",
            data=json.dumps({"id": "CAM-TEST-DEACT", "name": "Test Node", "location": "Perimeter"}),
            content_type="application/json",
        )
        deact_res = self.client.delete("/api/v1/cameras/CAM-TEST-DEACT/")
        self.assertEqual(deact_res.status_code, 200)
        self.assertEqual(deact_res.json()["status"], "deactivated")
        cam = Camera.objects.get(id="CAM-TEST-DEACT")
        self.assertEqual(cam.status, "OFFLINE")
        self.assertFalse(cam.is_live)

        del_res = self.client.delete("/api/v1/cameras/CAM-TEST-DEACT/?permanent=true")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.json()["status"], "deleted")
        self.assertFalse(Camera.objects.filter(id="CAM-TEST-DEACT").exists())


class WebSocketSurveillanceTest(unittest.IsolatedAsyncioTestCase):
    async def test_websocket_surveillance_connection(self):
        communicator = WebsocketCommunicator(application, "/ws/surveillance/")
        connected, _ = await communicator.connect()
        self.assertTrue(connected, "WebSocket failed to connect")

        # Expect connection established message
        response = await communicator.receive_json_from()
        self.assertEqual(response["type"], "connection_established")

        # Send ping
        await communicator.send_json_to({"type": "ping"})
        reply = await communicator.receive_json_from()
        self.assertEqual(reply["type"], "pong")

        await communicator.disconnect()


if __name__ == "__main__":
    unittest.main()
