import logging
import threading
import time
import uuid
import os
from collections import deque
from pathlib import Path
import cv2
from typing import Dict, Any, Tuple
from django.conf import settings
from ai_engine.detection.human_detector import HumanDetector
from ai_engine.detection.weapon_detector import WeaponDetector
from ai_engine.tracking.tracker import PersonTracker
from ai_engine.behavior.loitering_detector import LoiteringDetector
from ai_engine.behavior.behavior_analyzer import BehaviorAnalyzer
from ai_engine.behavior.zone_monitor import ZoneMonitor
from ai_engine.pose.pose_analyzer import PoseAnalyzer
from ai_engine.crowd.crowd_analyzer import CrowdAnalyzer
from ai_engine.vehicle.vehicle_analyzer import VehicleAnalyzer
from ai_engine.objects.object_interaction import ObjectInteractionAnalyzer
from ai_engine.anomaly.anomaly_engine import AnomalyEngine
from ai_engine.safety.fire_smoke_detector import FireSmokeDetector
from ai_engine.config.module_config import AIEngineConfig, PERFORMANCE_PRESETS, detect_frame_motion
from ai_engine.capabilities import build_capability_matrix
from ai_engine.utils.constants import (
    BEHAVIOR_AGGRESSION,
    BEHAVIOR_CROWD_PANIC,
    BEHAVIOR_FALL,
    BEHAVIOR_FIGHT,
    BEHAVIOR_LOITERING,
    BEHAVIOR_PURSUIT,
    BEHAVIOR_RESTRICTED_AREA,
    BEHAVIOR_RUNNING,
    BEHAVIOR_WEAPON,
    canonical_behavior,
)
from alerts.models import Alert, ActivityLog, SystemSetting
from cameras.models import Camera, TrackedPerson
from alerts.views import _broadcast_ws

logger = logging.getLogger(__name__)

ALERT_TOGGLE_DEFINITIONS = [
    {"key": "weapon", "label": BEHAVIOR_WEAPON, "severity": "CRITICAL", "default": True, "description": "COCO weapons (knife, bat, scissors) and custom firearms (weapons.pt)"},
    {"key": "fight", "label": BEHAVIOR_FIGHT, "severity": "CRITICAL", "default": True, "description": "Sustained close contact/overlap with high agitation"},
    {"key": "crowd_panic", "label": BEHAVIOR_CROWD_PANIC, "severity": "CRITICAL", "default": True, "description": "3+ subjects accelerating/sprinting simultaneously"},
    {"key": "restricted_area", "label": BEHAVIOR_RESTRICTED_AREA, "severity": "CRITICAL", "default": True, "description": "Restricted polygon zone entry or virtual tripwire crossing"},
    {"key": "aggression", "label": BEHAVIOR_AGGRESSION, "severity": "HIGH", "default": True, "description": "Rapid physical closing convergence between two subjects"},
    {"key": "fall", "label": BEHAVIOR_FALL, "severity": "HIGH", "default": True, "description": "Sustained horizontal collapse while stationary (>= 1.5s)"},
    {"key": "pursuit", "label": BEHAVIOR_PURSUIT, "severity": "HIGH", "default": True, "description": "Target-directed chase with aligned high-speed vectors"},
    {"key": "running", "label": BEHAVIOR_RUNNING, "severity": "MEDIUM", "default": True, "description": "Individual sustained running/sprinting velocity"},
    {"key": "loitering", "label": BEHAVIOR_LOITERING, "severity": "HIGH", "default": False, "description": "Staying inside a small radius beyond your custom dwell time"},
]
DEFAULT_ALERT_TOGGLES: Dict[str, bool] = {d["key"]: d["default"] for d in ALERT_TOGGLE_DEFINITIONS}
BEHAVIOR_TO_TOGGLE_KEY: Dict[str, str] = {d["label"]: d["key"] for d in ALERT_TOGGLE_DEFINITIONS}


class CameraPipelineContext:
    """Dedicated AI state pipeline context for a single camera stream."""
    def __init__(self, camera_id: str, service: "AIEngineService"):
        self.camera_id = camera_id
        self.service = service
        self.tracker = PersonTracker()
        self.loitering_detector = LoiteringDetector(
            distance_threshold=getattr(service, "loitering_distance_threshold", getattr(settings, "LOITERING_DISTANCE_THRESHOLD", 60.0)),
            time_threshold=getattr(service, "loitering_time_threshold", getattr(settings, "LOITERING_TIME_THRESHOLD", 30.0)),
        )
        self.loitering_detector.on_loitering_alert = lambda payload: service._handle_loitering_alert(payload, camera_id=camera_id)

        self.behavior_analyzer = BehaviorAnalyzer()
        self.behavior_analyzer.on_behavior_alert = lambda event: service._handle_behavior_alert(event, camera_id=camera_id)

        self.zone_monitor = ZoneMonitor()
        self.zone_monitor.on_breach_alert = lambda event: service._handle_breach_alert(event, camera_id=camera_id)

        self.crowd_analyzer = CrowdAnalyzer()
        self.vehicle_analyzer = VehicleAnalyzer()
        self.object_analyzer = ObjectInteractionAnalyzer()
        self.anomaly_engine = AnomalyEngine()
        self._prev_motion_gray = None
        self._last_camera_sync = 0.0
        self._last_inference_run_at = 0.0

        self.unique_track_ids = set()
        self.last_active_time = time.time()

        # Thread-safe observation state for decoupled high-FPS video rendering
        self.state_lock = threading.Lock()
        self.latest_tracks = []
        self.latest_vehicles = []
        self.latest_weapons = []
        self.latest_poses = []
        self.latest_loitering_results = []
        self.latest_behavior_events = []
        self.latest_breach_events = []
        self.latest_crowd = {}
        self.latest_vehicle_stats = {}
        self.latest_object_stats = {}
        self.latest_anomaly = {}
        self.latest_fire_smoke = {}
        self.latest_annotated_frame = None
        self.last_inference_timestamp = 0.0
        self.last_inference_latency_ms = 0.0
        self.inference_fps = 0.0
        self.display_fps = 0.0
        self._inference_count = 0
        self._last_fps_calc_time = time.time()

        self.latest_telemetry: Dict[str, Any] = {
            "camera_id": camera_id,
            "fps": 30,
            "inference_fps": 0.0,
            "inference_latency_ms": 0.0,
            "ai_status": "warming_up",
            "detectedPersons": 0,
            "detectedVehicles": 0,
            "detectedWeapons": 0,
            "trackedPersons": 0,
            "cumulativeTrackedPersons": 0,
            "loiteringPersons": 0,
            "runningPersons": 0,
            "fightingPairs": 0,
            "suspiciousActivity": 0,
            "helmetViolations": 0,
            "restrictedViolations": 0,
            "activeBehaviors": [],
            "weapons": [],
            "subjects": [],
        }

    def reset(self):
        """Resets this camera's pipeline state cleanly without affecting any other camera."""
        with self.state_lock:
            self.tracker = PersonTracker()
            self.loitering_detector.person_states.clear()
            self.behavior_analyzer.kinematics.clear()
            self.behavior_analyzer.fight_pair_since.clear()
            self.behavior_analyzer.active_fight_pairs.clear()
            self.behavior_analyzer.active_chase_pairs.clear()
            self.zone_monitor.prev_positions.clear()
            self.zone_monitor.prev_centers.clear()
            self.zone_monitor.zone_entry_times.clear()
            self.crowd_analyzer.reset()
            self.vehicle_analyzer.reset()
            self.object_analyzer.reset()
            self.anomaly_engine.reset()
            self._prev_motion_gray = None
            self.unique_track_ids.clear()
            self.latest_tracks.clear()
            self.latest_vehicles.clear()
            self.latest_weapons.clear()
            self.latest_poses.clear()
            self.latest_loitering_results.clear()
            self.latest_behavior_events.clear()
            self.latest_breach_events.clear()
            self.latest_crowd = {}
            self.latest_vehicle_stats = {}
            self.latest_object_stats = {}
            self.latest_anomaly = {}
            self.latest_fire_smoke = {}
            self.last_inference_timestamp = 0.0


class AIEngineService:
    MAX_ACTIVE_CONTEXTS = 16

    def __init__(self):
        self.config = AIEngineConfig(preset=getattr(settings, "AI_PERFORMANCE_PRESET", "balanced"))
        # 1. Multi-Class Object Detection (Shared YOLOv8 model with async non-blocking init)
        self.detector = HumanDetector(
            model_path=getattr(settings, "YOLO_MODEL_PATH", "ai_engine/models/yolov8s.pt"),
            conf_thresh=getattr(settings, "CONFIDENCE_THRESHOLD", 0.45),
            imgsz=getattr(settings, "YOLO_IMGSZ", (384, 640)),
            async_init=True,
            extended_classes=self.config.extended_classes,
        )
        self.weapon_detector = WeaponDetector(
            model_path=getattr(settings, "WEAPON_MODEL_PATH", ""),
            conf_thresh=getattr(settings, "WEAPON_CONFIDENCE_THRESHOLD", 0.55),
            imgsz=getattr(settings, "YOLO_IMGSZ", (384, 640)),
            async_init=True,
        )
        self.weapon_detector.on_weapon_alert = lambda event: self._handle_weapon_alert(event)

        # Optional specialized models (gracefully report weights_missing when absent)
        self.pose_analyzer = PoseAnalyzer(async_init=True)
        self.fire_smoke_detector = FireSmokeDetector(
            enable_experimental_heuristic=self.config.experimental_fire_heuristic,
            async_init=True,
        )

        self.active_camera_id = "CAM-02"
        self.started_at = time.time()
        self._latency_samples = deque(maxlen=120)
        self._contexts_lock = threading.Lock()
        self._contexts: Dict[str, CameraPipelineContext] = {}

        # Loitering alert defaults: DISABLED until operator explicitly enables & sets time threshold
        self.alert_toggles: Dict[str, bool] = dict(DEFAULT_ALERT_TOGGLES)
        self.loitering_time_threshold: float = float(getattr(settings, "LOITERING_TIME_THRESHOLD", 30.0))
        self.loitering_distance_threshold: float = float(getattr(settings, "LOITERING_DISTANCE_THRESHOLD", 60.0))
        self._load_loitering_settings()
        self._load_alert_toggles()

    def _load_alert_toggles(self):
        """Hydrates persisted per-behavior alert toggles from SystemSetting."""
        try:
            row = SystemSetting.objects.filter(key="alertToggles").first()
            if row and isinstance(row.value, dict):
                for key in DEFAULT_ALERT_TOGGLES:
                    if key in row.value:
                        self.alert_toggles[key] = bool(row.value[key])
                self.config.modules["loitering"] = bool(self.alert_toggles.get("loitering", False))
        except Exception as exc:
            logger.debug(f"Could not load persisted alertToggles (using defaults): {exc}")

    def is_alert_enabled(self, behavior: str) -> bool:
        canon = canonical_behavior(behavior)
        key = BEHAVIOR_TO_TOGGLE_KEY.get(canon)
        if key is None:
            return True
        return bool(self.alert_toggles.get(key, True))

    def get_alert_toggles(self) -> Dict[str, Any]:
        return {
            "toggles": dict(self.alert_toggles),
            "definitions": [
                {
                    "key": d["key"],
                    "label": d["label"],
                    "severity": d["severity"],
                    "description": d["description"],
                    "enabled": bool(self.alert_toggles.get(d["key"], d["default"])),
                }
                for d in ALERT_TOGGLE_DEFINITIONS
            ],
        }

    def apply_alert_toggles(self, updates: Dict[str, Any], persist: bool = True) -> Dict[str, Any]:
        if isinstance(updates, dict):
            for key, val in updates.items():
                if key in self.alert_toggles:
                    self.alert_toggles[key] = bool(val)
            if "loitering" in updates:
                self.config.update({"modules": {"loitering": bool(self.alert_toggles["loitering"])}})

        if persist:
            try:
                now_str = time.strftime("%Y-%m-%dT%H:%M:%S")
                SystemSetting.objects.update_or_create(
                    key="alertToggles",
                    defaults={"value": dict(self.alert_toggles), "updated_at": now_str},
                )
                if "loitering" in (updates or {}):
                    SystemSetting.objects.update_or_create(
                        key="loiteringSettings",
                        defaults={"value": self.get_loitering_settings(), "updated_at": now_str},
                    )
            except Exception as exc:
                logger.debug(f"Could not persist alertToggles: {exc}")
        return self.get_alert_toggles()

    def _load_loitering_settings(self):
        """Hydrates persisted loitering alert enable flag & thresholds from SystemSetting."""
        try:
            row = SystemSetting.objects.filter(key="loiteringSettings").first()
            if row and isinstance(row.value, dict):
                val = row.value
                enabled = bool(val.get("enabled", False))
                self.config.modules["loitering"] = enabled
                self.alert_toggles["loitering"] = enabled
                if "timeThreshold" in val:
                    self.loitering_time_threshold = max(1.0, min(3600.0, float(val["timeThreshold"])))
                if "distanceThreshold" in val:
                    self.loitering_distance_threshold = max(10.0, min(500.0, float(val["distanceThreshold"])))
        except Exception as exc:
            logger.debug(f"Could not load persisted loiteringSettings (using disabled default): {exc}")

    def get_loitering_settings(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self.alert_toggles.get("loitering", False)),
            "timeThreshold": round(float(self.loitering_time_threshold), 1),
            "distanceThreshold": round(float(self.loitering_distance_threshold), 1),
        }

    def apply_loitering_settings(
        self,
        enabled: bool = None,
        time_threshold: float = None,
        distance_threshold: float = None,
        camera_id: str = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Updates loitering alert enable flag & thresholds globally (or for a camera) and persists to DB."""
        if enabled is not None:
            flag = bool(enabled)
            self.config.update({"modules": {"loitering": flag}})
            self.alert_toggles["loitering"] = flag
        if time_threshold is not None:
            self.loitering_time_threshold = max(1.0, min(3600.0, float(time_threshold)))
        if distance_threshold is not None:
            self.loitering_distance_threshold = max(10.0, min(500.0, float(distance_threshold)))

        with self._contexts_lock:
            targets = (
                [self._contexts[camera_id]]
                if camera_id and camera_id in self._contexts
                else list(self._contexts.values())
            )
            for ctx in targets:
                if time_threshold is not None:
                    ctx.loitering_detector.time_threshold = self.loitering_time_threshold
                    for st in ctx.loitering_detector.person_states.values():
                        st.alert_triggered = False
                        st.is_loitering = False
                if distance_threshold is not None:
                    ctx.loitering_detector.distance_threshold = self.loitering_distance_threshold

        result = self.get_loitering_settings()
        if persist:
            try:
                now_str = time.strftime("%Y-%m-%dT%H:%M:%S")
                SystemSetting.objects.update_or_create(
                    key="loiteringSettings",
                    defaults={
                        "value": result,
                        "updated_at": now_str,
                    },
                )
                SystemSetting.objects.update_or_create(
                    key="alertToggles",
                    defaults={
                        "value": dict(self.alert_toggles),
                        "updated_at": now_str,
                    },
                )
            except Exception as exc:
                logger.debug(f"Could not persist loiteringSettings: {exc}")
        return result

    def apply_config(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Updates runtime module toggles and/or Shop-Lite / Balanced / Accurate preset."""
        cfg = self.config.update(payload)
        preset = PERFORMANCE_PRESETS[self.config.preset]
        models_dir = Path(settings.BASE_DIR).parent / "ai_engine" / "models"
        target_model = models_dir / preset["modelFile"]
        self.detector.reload(
            model_path=str(target_model) if target_model.is_file() else None,
            conf_thresh=self.config.conf_thresh,
            imgsz=preset["imgsz"],
            extended_classes=self.config.extended_classes,
        )
        self.fire_smoke_detector.enable_experimental_heuristic = self.config.experimental_fire_heuristic
        if not self.fire_smoke_detector.is_custom_loaded:
            self.fire_smoke_detector.status = (
                "experimental_heuristic" if self.config.experimental_fire_heuristic else "weights_missing"
            )
        # Keep loitering occlusion guard scaled to active AI preset FPS
        with self._contexts_lock:
            for ctx in self._contexts.values():
                ctx.loitering_detector.occlusion_gap_threshold = float(preset["loiteringOcclusionGap"])
        return cfg

    def get_capabilities(self) -> Dict[str, Any]:
        return {
            "matrix": build_capability_matrix(
                weapon_custom_loaded=self.weapon_detector.is_custom_loaded,
                pose_loaded=self.pose_analyzer.is_loaded,
                fire_custom_loaded=self.fire_smoke_detector.is_custom_loaded,
                fire_heuristic_enabled=self.config.experimental_fire_heuristic,
            ),
            "models": {
                "objectDetector": {"status": self.detector.status, "loaded": self.detector.is_loaded},
                "weaponDetector": self.weapon_detector.get_status_info(),
                "poseAnalyzer": self.pose_analyzer.get_status_info(),
                "fireSmokeDetector": self.fire_smoke_detector.get_status_info(),
            },
            "config": self.config.to_dict(),
        }

    def get_average_inference_latency_ms(self) -> float:
        if not self._latency_samples:
            return 0.0
        return round(sum(self._latency_samples) / len(self._latency_samples), 1)

    def get_uptime_seconds(self) -> float:
        return max(0.0, time.time() - self.started_at)

    def reload_weapon_detector(self, model_path: str = None, conf_thresh: float = None) -> Dict[str, Any]:
        """Hot-reloads custom weapon detection weights into the live inference pipeline."""
        target_path = model_path
        if target_path is None:
            default_weapons = Path(settings.BASE_DIR).parent / "ai_engine" / "models" / "weapons.pt"
            if default_weapons.is_file():
                target_path = str(default_weapons)
            else:
                target_path = getattr(settings, "WEAPON_MODEL_PATH", "")
        return self.weapon_detector.reload(model_path=target_path, conf_thresh=conf_thresh)

    def get_context(self, camera_id: str) -> CameraPipelineContext:
        """Retrieves or initializes an isolated pipeline context for the specified camera."""
        with self._contexts_lock:
            if camera_id in self._contexts:
                ctx = self._contexts[camera_id]
                ctx.last_active_time = time.time()
                return ctx

            # Enforce resource bounds via LRU eviction of idle contexts
            if len(self._contexts) >= self.MAX_ACTIVE_CONTEXTS:
                oldest_id = None
                oldest_time = float("inf")
                for cid, c in self._contexts.items():
                    if cid != "CAM-02" and c.last_active_time < oldest_time:
                        oldest_time = c.last_active_time
                        oldest_id = cid
                if oldest_id:
                    logger.info(f"Evicting idle camera context {oldest_id} to respect resource limit.")
                    del self._contexts[oldest_id]

            ctx = CameraPipelineContext(camera_id, self)
            self._contexts[camera_id] = ctx
            return ctx

    def reset_camera_context(self, camera_id: str):
        """Explicitly resets state for a single camera without affecting other cameras."""
        with self._contexts_lock:
            if camera_id in self._contexts:
                self._contexts[camera_id].reset()

    # Backwards compatibility properties for CAM-02 / active camera
    @property
    def tracker(self):
        return self.get_context(self.active_camera_id).tracker

    @property
    def loitering_detector(self):
        return self.get_context(self.active_camera_id).loitering_detector

    @property
    def behavior_analyzer(self):
        return self.get_context(self.active_camera_id).behavior_analyzer

    @property
    def zone_monitor(self):
        return self.get_context(self.active_camera_id).zone_monitor

    @property
    def latest_telemetry(self):
        return self.get_context(self.active_camera_id).latest_telemetry

    @latest_telemetry.setter
    def latest_telemetry(self, val):
        self.get_context(self.active_camera_id).latest_telemetry = val

    @property
    def unique_track_ids(self):
        return self.get_context(self.active_camera_id).unique_track_ids

    def _save_evidence_snapshot(self, alert_id: str, cam_id: str) -> str:
        """Saves real JPEG forensic frame snapshot to MEDIA_ROOT/snapshots/ when available."""
        try:
            ctx = self.get_context(cam_id)
            with ctx.state_lock:
                frame = ctx.latest_annotated_frame.copy() if ctx.latest_annotated_frame is not None else None
            if frame is None:
                return ""
            media_root = Path(getattr(settings, "MEDIA_ROOT", Path(settings.BASE_DIR) / "media"))
            snap_dir = media_root / "snapshots"
            snap_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{alert_id}.jpg"
            filepath = snap_dir / filename
            ok = cv2.imwrite(str(filepath), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ok and os.path.exists(filepath):
                media_url = getattr(settings, "MEDIA_URL", "/media/").rstrip("/")
                return f"{media_url}/snapshots/{filename}"
        except Exception as exc:
            logger.debug(f"Could not save snapshot for alert {alert_id}: {exc}")
        return ""

    def _persist_alert(self, alert_data: Dict[str, Any]):
        """Persists AI-generated alert with forensic snapshot to DB and broadcasts over WebSockets."""
        behavior = alert_data.get("behavior", "Suspicious Activity Detected")
        if not self.is_alert_enabled(behavior):
            logger.debug(f"Alert suppressed by toggle setting: {behavior}")
            return None
        try:
            new_id = alert_data.get("id") or f"TR-{uuid.uuid4().hex[:6].upper()}"
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
            now_time = time.strftime("%I:%M %p")
            cam_id = alert_data.get("camera", self.active_camera_id)
            person_id = alert_data.get("personId", "TRK-UNKNOWN")
            risk_score = alert_data.get("riskScore", 85)
            severity = alert_data.get("severity", "HIGH")
            desc = alert_data.get("description", "Automated AI anomaly detection flagged behavioral deviation.")

            snapshot_url = alert_data.get("snapshotUrl") or self._save_evidence_snapshot(new_id, cam_id)

            cam_record = Camera.objects.filter(id=cam_id).first()
            camera_name = alert_data.get("cameraName") or (cam_record.name if cam_record else f"Live Feed ({cam_id})")
            camera_location = alert_data.get("location") or (cam_record.location if cam_record else f"Monitored Sector ({cam_id})")
            camera_zone = alert_data.get("zone") or (cam_record.zone if cam_record else "Default Perimeter")

            alert = Alert.objects.create(
                id=new_id,
                camera=cam_id,
                camera_name=camera_name,
                location=camera_location,
                zone=camera_zone,
                behavior=behavior,
                risk_score=risk_score,
                severity=severity,
                timestamp=now_iso,
                time_formatted=now_time,
                status="NEW",
                person_id=person_id,
                description=desc,
                confidence=alert_data.get("confidence", 0.92),
                dwell_time=alert_data.get("dwellTime"),
                trajectory=alert_data.get("trajectory") or [
                    {"time": now_time, "note": f"Event flagged by TRINETRA AI engine for {person_id}"}
                ],
                recommended_action=alert_data.get("recommendedAction", "Verify camera feed. Dispatch security marshal if required."),
                snapshot_url=snapshot_url,
                tags=alert_data.get("tags") or ["AI Engine", "Real-Time Alert"],
            )

            # Activity log
            act_id = f"act-{uuid.uuid4().hex[:6]}"
            icon = "shield-alert" if severity in ["CRITICAL", "HIGH"] else "alert-triangle"
            ActivityLog.objects.create(
                id=act_id,
                time=now_time,
                timestamp=now_iso,
                camera=cam_id,
                camera_name=alert.camera_name,
                event_type=behavior,
                description=desc,
                risk_level=severity,
                risk_score=risk_score,
                person_id=person_id,
                icon_type=icon,
            )

            # Camera status update
            Camera.objects.filter(id=cam_id).update(status="ALERT")

            # Update tracked person
            if person_id and person_id != "TRK-UNKNOWN":
                try:
                    person = TrackedPerson.objects.get(tracking_id=person_id)
                    person.last_seen_camera = cam_id
                    person.last_seen_time = now_time
                    person.risk_level = severity
                    person.risk_score = max(person.risk_score, risk_score)
                    a_list = list(person.associated_alerts or [])
                    if new_id not in a_list:
                        a_list.append(new_id)
                        person.associated_alerts = a_list
                    person.save()
                except TrackedPerson.DoesNotExist:
                    pass

            alert_dict = alert.to_dict()
            _broadcast_ws("new_alert", alert_dict)
            return alert_dict
        except Exception as exc:
            logger.error(f"Failed to persist AI alert to Django database: {exc}")
            return alert_data

    def _handle_loitering_alert(self, alert_data: Dict[str, Any], camera_id: str = None, force: bool = False):
        # Hard safety guard: never generate loitering alerts unless explicitly enabled
        if not force and not self.config.is_enabled("loitering"):
            logger.debug("Loitering alert suppressed because loitering alerts are disabled.")
            return
        target_cam = camera_id or alert_data.get("camera") or self.active_camera_id
        logger.info(f"AI Engine emitted Loitering Alert on {target_cam}: {alert_data}")
        tid = alert_data.get("track_id", "Unknown")
        dwell = alert_data.get("dwell_time", 10.0)
        self._persist_alert({
            "camera": target_cam,
            "behavior": BEHAVIOR_LOITERING,
            "riskScore": min(95, int(60 + dwell * 2)),
            "severity": "HIGH" if dwell < 20 else "CRITICAL",
            "personId": f"TRK-{tid}",
            "description": f"Subject TRK-{tid} detected loitering in monitored area for {dwell:.1f}s exceeding threshold.",
            "dwellTime": dwell,
            "recommendedAction": f"Observe camera feed {target_cam}. Verify subject authorization if loitering persists.",
            "tags": ["Loitering", "Real-Time AI", "Dwell Time"],
        })

    def _handle_behavior_alert(self, event: Dict[str, Any], camera_id: str = None):
        target_cam = camera_id or event.get("camera") or self.active_camera_id
        logger.warning(f"AI Engine emitted Behavior Alert: {event['behavior']} on {target_cam}")
        self._persist_alert({
            "camera": target_cam,
            "behavior": event["behavior"],
            "severity": event.get("severity", "HIGH"),
            "riskScore": event.get("riskScore", 85),
            "personId": event.get("personId", "TRK-UNKNOWN"),
            "description": event.get("description", ""),
            "recommendedAction": event.get("recommendedAction", "Verify camera feed. Dispatch security marshal if required."),
            "tags": event.get("tags") or ["Kinetic Analyzer", "Anomaly"],
        })

    def _handle_weapon_alert(self, event: Dict[str, Any], camera_id: str = None):
        target_cam = camera_id or event.get("camera") or self.active_camera_id
        logger.critical(f"AI Engine emitted WEAPON ALERT ({event.get('weaponLabel')}) on {target_cam}")
        self._persist_alert({
            "camera": target_cam,
            "behavior": event["behavior"],
            "severity": "CRITICAL",
            "riskScore": event.get("riskScore", 92),
            "confidence": event.get("confidence", 0.0),
            "personId": event.get("personId", "TRK-UNKNOWN"),
            "description": event.get("description", "Potential weapon detected."),
            "recommendedAction": event.get(
                "recommendedAction",
                "Immediate security dispatch required. Verify live feed and initiate lockdown protocol if confirmed.",
            ),
            "tags": event.get("tags") or ["Weapon Alert", "Critical Incident"],
        })

    def _handle_breach_alert(self, event: Dict[str, Any], camera_id: str = None):
        target_cam = camera_id or event.get("camera_id") or self.active_camera_id
        logger.warning(f"AI Engine emitted Perimeter Breach Alert: {event} on {target_cam}")
        tid = event.get("track_id", "Unknown")
        zone_label = event.get("zone_name") or event.get("tripwire_name") or "Restricted Zone"
        self._persist_alert({
            "camera": target_cam,
            "behavior": BEHAVIOR_RESTRICTED_AREA,
            "severity": "CRITICAL",
            "riskScore": 94,
            "personId": f"TRK-{tid}",
            "description": f"Subject TRK-{tid} crossed virtual security boundary into {zone_label} without authorization.",
            "recommendedAction": "Dispatch immediate patrol to perimeter boundary. Verify credential authorization.",
            "tags": ["Perimeter Breach", "Virtual Tripwire", "High Security"],
        })

    def run_inference_on_frame(self, frame, camera_id: str = "CAM-02") -> Dict[str, Any]:
        """
        Executes AI inference (YOLOv8 + ByteTrack + Behavioral Analysis) in the background AI worker.
        Does not block video capture or frame delivery.
        """
        self.active_camera_id = camera_id
        ctx = self.get_context(camera_id)

        if not self.detector.is_loaded:
            with ctx.state_lock:
                ctx.latest_telemetry["ai_status"] = self.detector.status
            return ctx.latest_telemetry

        now_wall = time.time()
        # Optional AI FPS cap + safe motion-gating (only skips when NO motion AND NO active tracked persons)
        if self.config.max_ai_fps > 0 and ctx._last_inference_run_at > 0:
            min_interval = 1.0 / self.config.max_ai_fps
            if (now_wall - ctx._last_inference_run_at) < min_interval and self.config.preset == "lite":
                return ctx.latest_telemetry

        if self.config.motion_gating and frame is not None:
            has_motion, next_gray = detect_frame_motion(ctx._prev_motion_gray, frame)
            ctx._prev_motion_gray = next_gray
            if not has_motion and len(ctx.latest_tracks) == 0 and ctx.last_inference_timestamp > 0:
                return ctx.latest_telemetry

        ctx._last_inference_run_at = now_wall
        t0 = time.perf_counter()

        # 1. Detection (Shared YOLO model with configurable class scope & imgsz)
        detections = self.detector.detect(frame) if self.config.is_enabled("object_detection") else []
        person_detections = [d for d in detections if d.get("category") == "person"]
        vehicle_detections = [d for d in detections if d.get("category") == "vehicle"]
        coco_weapon_detections = [d for d in detections if d.get("category") == "weapon"]
        item_and_bag_detections = [d for d in detections if d.get("category") in ("bag", "item")]

        # 2. Tracking (Per-camera isolated Kalman-IoU tracker)
        tracks = ctx.tracker.update(person_detections, frame=frame) if self.config.is_enabled("tracking") else []
        for t in tracks:
            ctx.unique_track_ids.add(t["track_id"])

        # 2b. Weapon Detection (COCO weapon classes + optional custom firearm weights)
        weapon_detections = (
            self.weapon_detector.detect(
                frame,
                coco_weapons=coco_weapon_detections,
                tracks=tracks,
                camera_id=camera_id,
            )
            if self.config.is_enabled("weapon_detection")
            else []
        )

        # 3. Loitering (Per-camera isolated loitering engine)
        loitering_results = ctx.loitering_detector.update(tracks) if self.config.is_enabled("loitering") else []
        loitering_count = sum(1 for r in loitering_results if r.get("is_loitering"))

        frame_size = (frame.shape[1], frame.shape[0]) if frame is not None and hasattr(frame, "shape") else None

        # 4. Kinetic Behaviors (Running, Fights, Aggression, Chasing, Falls, Crowd Panic)
        behavior_events = (
            ctx.behavior_analyzer.update(tracks, camera_id=camera_id, frame_size=frame_size)
            if self.config.is_enabled("behavior")
            else []
        )
        running_count = sum(1 for k in ctx.behavior_analyzer.kinematics.values() if k.is_running)
        fighting_pairs_count = len(ctx.behavior_analyzer.active_fight_pairs)

        # 5. Zone Breach (Per-camera isolated zone monitor, foot-point ground-plane check)
        breach_events = (
            ctx.zone_monitor.update(tracks, camera_id=camera_id, frame_size=frame_size)
            if self.config.is_enabled("zone_monitoring")
            else []
        )

        # 6. Optional specialized modules (Crowd, Vehicles, Object Interaction, Pose, Fire/Smoke, Anomaly)
        crowd_stats = (
            ctx.crowd_analyzer.update(
                tracks,
                frame=frame,
                frame_size=frame_size,
                enable_optical_flow=self.config.enable_optical_flow,
            )
            if self.config.is_enabled("crowd_analysis")
            else {}
        )
        vehicle_stats = (
            ctx.vehicle_analyzer.update(vehicle_detections, frame_size=frame_size)
            if self.config.is_enabled("vehicle_analysis")
            else {}
        )
        object_stats = (
            ctx.object_analyzer.update(item_and_bag_detections, tracks, frame_size=frame_size)
            if self.config.is_enabled("object_interaction")
            else {}
        )
        poses = (
            self.pose_analyzer.estimate(frame)
            if (self.config.is_enabled("pose_estimation") and self.pose_analyzer.is_loaded)
            else []
        )
        fire_smoke = (
            self.fire_smoke_detector.detect(frame)
            if self.config.is_enabled("fire_smoke_detection")
            else {"fireDetected": False, "smokeDetected": False, "detections": []}
        )

        observed_events = [be["behavior"] for be in behavior_events]
        if weapon_detections:
            observed_events.append("Weapon Detected")
        if breach_events:
            observed_events.append("Perimeter Breach")
        anomaly_stats = (
            ctx.anomaly_engine.update(
                person_count=len(person_detections),
                vehicle_count=len(vehicle_detections),
                crowd_speed=float(crowd_stats.get("avgSpeedPxPerSec", 0.0)),
                motion_energy=float(crowd_stats.get("opticalFlowEnergy", 0.0)),
                frame=frame,
                observed_events=observed_events,
            )
            if self.config.is_enabled("anomaly_detection")
            else {}
        )

        dt_ms = (time.perf_counter() - t0) * 1000
        self._latency_samples.append(dt_ms)

        # Atomically update context's latest observation state
        now = time.time()
        with ctx.state_lock:
            ctx.latest_tracks = tracks
            ctx.latest_vehicles = vehicle_detections
            ctx.latest_weapons = weapon_detections
            ctx.latest_poses = poses
            ctx.latest_loitering_results = loitering_results
            ctx.latest_behavior_events = behavior_events
            ctx.latest_breach_events = breach_events
            ctx.latest_crowd = crowd_stats
            ctx.latest_vehicle_stats = vehicle_stats
            ctx.latest_object_stats = object_stats
            ctx.latest_anomaly = anomaly_stats
            ctx.latest_fire_smoke = fire_smoke
            ctx.last_inference_timestamp = now
            ctx.last_inference_latency_ms = round(dt_ms, 1)
            ctx._inference_count += 1
            elapsed_fps = now - ctx._last_fps_calc_time
            if elapsed_fps >= 1.0:
                ctx.inference_fps = round(ctx._inference_count / elapsed_fps, 1)
                ctx._inference_count = 0
                ctx._last_fps_calc_time = now

            active_behaviors = []
            if loitering_count > 0:
                active_behaviors.append("Loitering")
            if running_count > 0:
                active_behaviors.append("Running")
            if fighting_pairs_count > 0:
                active_behaviors.append("Fight")
            if weapon_detections:
                active_behaviors.append("Weapon Detected")
            for be in behavior_events:
                active_behaviors.append(be["behavior"])
            for br in breach_events:
                active_behaviors.append("Perimeter Breach")

            has_suspicious = 1 if (
                loitering_count > 0
                or running_count > 0
                or fighting_pairs_count > 0
                or len(weapon_detections) > 0
                or len(behavior_events) > 0
                or len(breach_events) > 0
            ) else 0

            ctx.latest_telemetry = {
                "camera_id": camera_id,
                "fps": round(ctx.display_fps, 1) if ctx.display_fps > 0 else 0.0,
                "inference_fps": ctx.inference_fps,
                "inference_latency_ms": ctx.last_inference_latency_ms,
                "avg_inference_latency_ms": self.get_average_inference_latency_ms(),
                "ai_status": "ready",
                "detectedPersons": len(person_detections),
                "detectedVehicles": len(vehicle_detections),
                "detectedWeapons": len(weapon_detections),
                "trackedPersons": len(tracks),
                "cumulativeTrackedPersons": max(len(ctx.unique_track_ids), len(tracks)),
                "loiteringPersons": loitering_count,
                "runningPersons": running_count,
                "fightingPairs": fighting_pairs_count,
                "suspiciousActivity": has_suspicious,
                "helmetViolations": 0,
                "restrictedViolations": len(breach_events),
                "activeBehaviors": list(set(active_behaviors)),
                "weapons": [
                    {
                        "label": w["label"],
                        "confidence": w["confidence"],
                        "bbox": w["bbox"],
                        "source": w.get("source", "coco"),
                        "associated_track_id": w.get("associated_track_id"),
                    }
                    for w in weapon_detections
                ],
                "crowd": crowd_stats,
                "vehicleStats": {
                    "activeCount": vehicle_stats.get("activeCount", len(vehicle_detections)),
                    "cumulativeCount": vehicle_stats.get("cumulativeCount", 0),
                    "congestionLevel": vehicle_stats.get("congestionLevel", "LOW"),
                    "wrongWayCount": vehicle_stats.get("wrongWayCount", 0),
                },
                "objectStats": {
                    "trackedObjectCount": object_stats.get("trackedObjectCount", 0),
                    "unattendedCount": object_stats.get("unattendedCount", 0),
                },
                "anomalyCount": anomaly_stats.get("anomalyCount", 0),
                "fireSmoke": fire_smoke,
                "subjects": [
                    {
                        "track_id": r["track_id"],
                        "dwell_time": r["dwell_time"],
                        "speed": r["speed"],
                        "speed_unit": r.get("speed_unit", "px/s"),
                        "is_loitering": r["is_loitering"],
                    }
                    for r in loitering_results
                ]
            }

        # Per-camera throttled sync to Camera detections in database
        if now - ctx._last_camera_sync >= 5.0:
            ctx._last_camera_sync = now
            try:
                Camera.objects.filter(id=camera_id).update(
                    detections={
                        "vehicles": len(vehicle_detections),
                        "weapons": len(weapon_detections),
                        "pedestrians": len(person_detections),
                        "trackedPersons": len(tracks),
                        "cumulativeTracked": max(len(ctx.unique_track_ids), len(tracks)),
                        "loiteringCount": loitering_count,
                        "runningCount": running_count,
                        "fightingPairs": fighting_pairs_count,
                        "suspiciousActivity": has_suspicious,
                        "restrictedViolations": len(breach_events),
                    }
                )
            except Exception:
                pass

        return ctx.latest_telemetry

    def annotate_frame(self, frame, camera_id: str = "CAM-02", display_fps: float = 0.0):
        """
        Renders HUD overlays, bounding boxes, tripwires, and telemetry on the current video frame.
        Executes in ~3-5ms without blocking the display loop.
        Fades or suppresses bounding boxes if inference observation is older than 0.7s.
        """
        ctx = self.get_context(camera_id)
        now = time.time()

        with ctx.state_lock:
            obs_age = now - ctx.last_inference_timestamp
            is_obs_fresh = (obs_age <= 0.7) and (ctx.last_inference_timestamp > 0)
            tracks_to_draw = list(ctx.latest_tracks) if is_obs_fresh else []
            vehicles_to_draw = list(ctx.latest_vehicles) if is_obs_fresh else []
            weapons_to_draw = list(ctx.latest_weapons) if is_obs_fresh else []
            poses_to_draw = list(ctx.latest_poses) if is_obs_fresh else []
            loitering_to_draw = list(ctx.latest_loitering_results) if is_obs_fresh else []
            ai_fps = ctx.inference_fps
            ai_lat = ctx.last_inference_latency_ms
            if display_fps > 0:
                ctx.display_fps = display_fps

        # 1. Zone boundaries & tripwires
        annotated_frame = ctx.zone_monitor.annotate_frame(frame)

        # 2. Loitering overlays
        annotated_frame = ctx.loitering_detector.annotate_frame(annotated_frame, loitering_to_draw)

        # 3. Behavior kinematics overlays (only fresh active tracks!)
        active_draw_ids = {t["track_id"] for t in tracks_to_draw}
        annotated_frame = ctx.behavior_analyzer.annotate_frame(annotated_frame, active_ids=active_draw_ids)

        # 3a. Optional YOLOv8-Pose skeletal overlays
        if poses_to_draw:
            annotated_frame = self.pose_analyzer.annotate_frame(annotated_frame, poses_to_draw)

        # 3b. Weapon bounding box overlays
        annotated_frame = self.weapon_detector.annotate_frame(annotated_frame, weapons_to_draw)

        # 4. Vehicle bounding boxes
        for v in vehicles_to_draw:
            bx1, by1, bx2, by2 = v["bbox"]
            v_label = f"{v['label'].upper()} {int(v['confidence'] * 100)}%"
            cv2.rectangle(annotated_frame, (bx1, by1), (bx2, by2), (255, 180, 0), 2)
            (tw, th), _ = cv2.getTextSize(v_label, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
            cv2.rectangle(annotated_frame, (bx1, max(0, by1 - 18)), (bx1 + tw + 6, max(18, by1)), (255, 180, 0), -1)
            cv2.putText(annotated_frame, v_label, (bx1 + 3, max(14, by1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)

        # 5. Top HUD Banner
        if not self.detector.is_loaded:
            # Model is still warming up in background
            cv2.rectangle(annotated_frame, (8, 8), (520, 30), (15, 20, 50), -1)
            cv2.rectangle(annotated_frame, (8, 8), (520, 30), (0, 180, 255), 1)
            hud_text = f"TRINETRA AI ENGINE | NODE: {camera_id} | AI INITIALIZING (BACKGROUND)..."
            cv2.putText(annotated_frame, hud_text, (14, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 220, 255), 1, cv2.LINE_AA)
        else:
            disp_str = f"{display_fps:.1f} FPS" if display_fps > 0 else "25.0 FPS"
            ai_str = f"{ai_fps:.1f} FPS ({ai_lat:.0f}ms)" if ai_fps > 0 else "ACTIVE"
            hud_text = f"TRINETRA AI | NODE: {camera_id} | DISP: {disp_str} | AI: {ai_str} | PERSONS: {len(tracks_to_draw)}"
            cv2.rectangle(annotated_frame, (8, 8), (560, 30), (10, 15, 25), -1)
            cv2.rectangle(annotated_frame, (8, 8), (560, 30), (0, 230, 255), 1)
            cv2.putText(annotated_frame, hud_text, (14, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 230, 255), 1, cv2.LINE_AA)

        with ctx.state_lock:
            ctx.latest_annotated_frame = annotated_frame.copy()

        return annotated_frame

    def process_frame(self, frame, camera_id: str = "CAM-02") -> Tuple[Any, Dict[str, Any]]:
        """Synchronous process_frame for backwards compatibility and unit tests."""
        telemetry = self.run_inference_on_frame(frame, camera_id=camera_id)
        annotated = self.annotate_frame(frame, camera_id=camera_id)
        return annotated, telemetry

class _LazyAIEngineService:
    def __init__(self):
        self._instance = None
        self._lock = threading.Lock()

    def _get(self):
        if self._instance is None:
            with self._lock:
                if self._instance is None:
                    self._instance = AIEngineService()
        return self._instance

    def __getattr__(self, name):
        return getattr(self._get(), name)

ai_engine_service = _LazyAIEngineService()
