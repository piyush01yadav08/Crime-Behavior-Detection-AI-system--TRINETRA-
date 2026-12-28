import os
import sys
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_engine.anomaly.anomaly_engine import AnomalyEngine
from ai_engine.behavior.behavior_analyzer import BehaviorAnalyzer
from ai_engine.behavior.loitering_detector import LoiteringDetector
from ai_engine.behavior.zone_monitor import ZoneMonitor
from ai_engine.capabilities import build_capability_matrix
from ai_engine.config.module_config import AIEngineConfig, detect_frame_motion
from ai_engine.crowd.crowd_analyzer import CrowdAnalyzer
from ai_engine.detection.human_detector import classify_coco_label
from ai_engine.objects.object_interaction import ObjectInteractionAnalyzer
from ai_engine.pose.pose_analyzer import PoseAnalyzer, analyze_keypoints
from ai_engine.safety.fire_smoke_detector import FireSmokeDetector
from ai_engine.vehicle.vehicle_analyzer import VehicleAnalyzer


class MultiModelModulesTest(unittest.TestCase):
    def test_extended_coco_category_classification(self):
        self.assertEqual(classify_coco_label("person"), "person")
        self.assertEqual(classify_coco_label("train"), "vehicle")
        self.assertEqual(classify_coco_label("airplane"), "vehicle")
        self.assertEqual(classify_coco_label("dog"), "animal")
        self.assertEqual(classify_coco_label("backpack"), "bag")
        self.assertEqual(classify_coco_label("laptop"), "item")
        self.assertEqual(classify_coco_label("cell phone"), "item")
        self.assertEqual(classify_coco_label("traffic light"), "traffic")
        self.assertEqual(classify_coco_label("chair"), "furniture")
        self.assertEqual(classify_coco_label("knife"), "weapon")

    def test_zone_monitor_clears_stale_violators_on_disappear(self):
        zm = ZoneMonitor(frame_size=(640, 480))
        zm.update([{"track_id": 501, "bbox": [500, 320, 560, 420], "center": (530, 370)}])
        self.assertIn(501, zm.zones["ZONE-HIGH-SEC"].active_violators)
        # Track disappears
        zm.update([])
        self.assertNotIn(501, zm.zones["ZONE-HIGH-SEC"].active_violators)
        self.assertNotIn(("ZONE-HIGH-SEC", 501), zm.zone_entry_times)

    def test_behavior_analyzer_respects_custom_run_duration(self):
        ba = BehaviorAnalyzer(run_duration_thresh=0.10, fight_duration_thresh=0.20)
        ba.update([{"track_id": 1, "bbox": [10, 10, 50, 110], "center": (30, 60)}])
        time.sleep(0.08)
        ba.update([{"track_id": 1, "bbox": [110, 10, 150, 110], "center": (130, 60)}])
        time.sleep(0.12)
        events = ba.update([{"track_id": 1, "bbox": [260, 10, 300, 110], "center": (280, 60)}])
        self.assertTrue(ba.kinematics[1].is_running)
        self.assertTrue(any(e["behavior"] == "Running / Sprinting Detected" for e in events))

    def test_loitering_scaled_occlusion_gap(self):
        ld = LoiteringDetector(distance_threshold=60.0, time_threshold=0.35, occlusion_gap_threshold=0.8)
        trk = [{"track_id": 7, "bbox": [100, 100, 140, 200], "center": (120, 150)}]
        ld.update(trk)
        time.sleep(0.42)
        res = ld.update(trk)
        self.assertTrue(res[0]["is_loitering"])

    def test_pose_keypoint_analysis_standing_and_raised_hands(self):
        # 17 COCO keypoints [x, y, conf] for upright standing with left hand raised
        kps = [[300, 60, 0.9]]  # nose
        kps += [[290, 50, 0.9], [310, 50, 0.9], [280, 55, 0.9], [320, 55, 0.9]]  # eyes, ears
        kps += [[270, 120, 0.9], [330, 120, 0.9]]  # shoulders
        kps += [[255, 90, 0.9], [345, 175, 0.9]]   # elbows
        kps += [[250, 55, 0.9], [350, 225, 0.9]]   # wrists (left raised!)
        kps += [[280, 230, 0.9], [320, 230, 0.9]]  # hips
        kps += [[280, 320, 0.9], [320, 320, 0.9]]  # knees
        kps += [[280, 410, 0.9], [320, 410, 0.9]]  # ankles
        analysis = analyze_keypoints(kps)
        self.assertEqual(analysis["posture"], "standing")
        self.assertTrue(analysis["handsRaised"])
        self.assertIn("Raising hands", analysis["activities"])

        pa = PoseAnalyzer(model_path="nonexistent_pose.pt")
        self.assertFalse(pa.is_loaded)
        self.assertEqual(pa.status, "weights_missing")

    def test_crowd_analyzer_queue_density_and_flow(self):
        ca = CrowdAnalyzer(congestion_threshold=5)
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        tracks = [
            {"track_id": i, "center": (100 + i * 65, 200), "bbox": [80 + i * 65, 150, 120 + i * 65, 250]}
            for i in range(5)
        ]
        res = ca.update(tracks, frame=frame, frame_size=(640, 360), enable_optical_flow=True)
        self.assertEqual(res["count"], 5)
        self.assertEqual(res["densityLevel"], "CRITICAL")
        self.assertGreaterEqual(res["queueLength"], 3)
        self.assertTrue(res["congestion"])

    def test_vehicle_analyzer_wrong_way_and_stationary(self):
        va = VehicleAnalyzer(expected_direction=(1.0, 0.0), stationary_seconds_thresh=0.1)
        det_a = [{"bbox": [200, 150, 280, 210], "confidence": 0.9, "label": "car", "category": "vehicle"}]
        va.update(det_a, frame_size=(640, 480))
        time.sleep(0.12)
        # Shift 25px left (IoU > 0.50 so tracker preserves ID; speed ~208 px/s against +x flow)
        det_b = [{"bbox": [175, 150, 255, 210], "confidence": 0.9, "label": "car", "category": "vehicle"}]
        res = va.update(det_b, frame_size=(640, 480))
        self.assertEqual(res["activeCount"], 1)
        self.assertEqual(res["wrongWayCount"], 1)
        self.assertTrue(any(e["type"] == "wrong_way_indicator" for e in res["events"]))

    def test_object_interaction_unattended_and_disappeared(self):
        oa = ObjectInteractionAnalyzer(unattended_seconds=0.1, disappear_seconds=0.1)
        bag = [{"bbox": [300, 300, 350, 360], "confidence": 0.85, "label": "backpack", "category": "bag"}]
        res1 = oa.update(bag, person_tracks=[], frame_size=(640, 480))
        self.assertTrue(any(e["type"] == "object_appeared" for e in res1["events"]))
        time.sleep(0.15)
        res2 = oa.update(bag, person_tracks=[], frame_size=(640, 480))
        self.assertTrue(any(e["type"] == "unattended_baggage" for e in res2["events"]))
        self.assertEqual(res2["unattendedCount"], 1)
        time.sleep(0.15)
        res3 = oa.update([], person_tracks=[], frame_size=(640, 480))
        self.assertTrue(any(e["type"] == "object_disappeared" for e in res3["events"]))

    def test_anomaly_engine_baseline_and_low_light(self):
        ae = AnomalyEngine(warmup_samples=10, z_threshold=2.5, night_luma_thresh=50.0)
        dark = np.full((100, 100, 3), 20, dtype=np.uint8)
        for _ in range(10):
            ae.update(person_count=1, frame=dark)
        res = ae.update(person_count=8, frame=dark)
        self.assertTrue(res["baselineReady"])
        self.assertTrue(res["lowLightActivity"])
        kinds = {a["kind"] for a in res["anomalies"]}
        self.assertIn("UNCERTAIN_ANOMALY", kinds)
        self.assertIn("OBSERVED_EVENT", kinds)

    def test_fire_smoke_detector_honest_modes(self):
        fs_off = FireSmokeDetector(model_path="missing.pt", enable_experimental_heuristic=False)
        self.assertEqual(fs_off.status, "weights_missing")
        bright_orange = np.full((120, 160, 3), (0, 165, 255), dtype=np.uint8)  # BGR orange
        res_off = fs_off.detect(bright_orange)
        self.assertFalse(res_off["fireDetected"])

        fs_exp = FireSmokeDetector(model_path="missing.pt", enable_experimental_heuristic=True)
        res_exp = fs_exp.detect(bright_orange)
        self.assertTrue(res_exp["fireDetected"])
        self.assertTrue(res_exp["experimental"])
        self.assertTrue(res_exp["requiresVerification"])

    def test_module_config_presets_and_motion_gate(self):
        cfg = AIEngineConfig(preset="lite")
        self.assertEqual(cfg.preset, "lite")
        self.assertTrue(cfg.motion_gating)
        self.assertEqual(cfg.max_ai_fps, 4.0)

        cfg.update({"preset": "accurate", "modules": {"pose_estimation": True}})
        self.assertEqual(cfg.preset, "accurate")
        self.assertTrue(cfg.is_enabled("pose_estimation"))
        self.assertTrue(cfg.enable_optical_flow)

        static = np.zeros((180, 320, 3), dtype=np.uint8)
        _, g1 = detect_frame_motion(None, static)
        has_m, g2 = detect_frame_motion(g1, static)
        self.assertFalse(has_m)
        moved = static.copy()
        cv2.rectangle(moved, (40, 40), (140, 140), (255, 255, 255), -1)
        has_m2, _ = detect_frame_motion(g2, moved)
        self.assertTrue(has_m2)

    def test_capability_matrix_honesty(self):
        matrix = build_capability_matrix(weapon_custom_loaded=False, pose_loaded=False, fire_custom_loaded=False)
        self.assertEqual(len(matrix), 20)
        by_cat = {r["category"]: r for r in matrix}
        self.assertEqual(by_cat["5. Face & Head Analysis"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(by_cat["6. Hand & Finger Movement Analysis"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(by_cat["20. Fire/Smoke Heuristic Fallback"]["status"], "EXPERIMENTAL")


if __name__ == "__main__":
    unittest.main()
