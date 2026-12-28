"""
Human Pose Estimation & Skeletal Movement Analyzer (YOLOv8-Pose).

Loads local COCO 17-keypoint pose weights (e.g. `ai_engine/models/yolov8n-pose.pt`).
When pose weights are not present on disk, cleanly reports `status="weights_missing"`
and emits zero fabricated keypoints.
"""
import math
import os
import threading
import logging
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# COCO 17-keypoint indices
KP_NOSE = 0
KP_L_EYE, KP_R_EYE = 1, 2
KP_L_EAR, KP_R_EAR = 3, 4
KP_L_SHOULDER, KP_R_SHOULDER = 5, 6
KP_L_ELBOW, KP_R_ELBOW = 7, 8
KP_L_WRIST, KP_R_WRIST = 9, 10
KP_L_HIP, KP_R_HIP = 11, 12
KP_L_KNEE, KP_R_KNEE = 13, 14
KP_L_ANKLE, KP_R_ANKLE = 15, 16

SKELETON_EDGES = [
    (KP_L_SHOULDER, KP_R_SHOULDER),
    (KP_L_SHOULDER, KP_L_ELBOW), (KP_L_ELBOW, KP_L_WRIST),
    (KP_R_SHOULDER, KP_R_ELBOW), (KP_R_ELBOW, KP_R_WRIST),
    (KP_L_SHOULDER, KP_L_HIP), (KP_R_SHOULDER, KP_R_HIP),
    (KP_L_HIP, KP_R_HIP),
    (KP_L_HIP, KP_L_KNEE), (KP_L_KNEE, KP_L_ANKLE),
    (KP_R_HIP, KP_R_KNEE), (KP_R_KNEE, KP_R_ANKLE),
    (KP_NOSE, KP_L_SHOULDER), (KP_NOSE, KP_R_SHOULDER),
]


def _angle_deg(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> Optional[float]:
    """Angle ABC in degrees."""
    ba = (a[0] - b[0], a[1] - b[1])
    bc = (c[0] - b[0], c[1] - b[1])
    mag_ba = math.hypot(*ba)
    mag_bc = math.hypot(*bc)
    if mag_ba < 1e-3 or mag_bc < 1e-3:
        return None
    cos_ang = max(-1.0, min(1.0, (ba[0] * bc[0] + ba[1] * bc[1]) / (mag_ba * mag_bc)))
    return round(math.degrees(math.acos(cos_ang)), 1)


def _midpoint(p1: Tuple[float, float], p2: Tuple[float, float]) -> Tuple[float, float]:
    return ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)


def analyze_keypoints(kps: List[List[float]], kp_conf_thresh: float = 0.30) -> Dict[str, Any]:
    """
    Computes observable posture, joint angles, orientation, and activity indicators
    from a single person's 17 COCO keypoints [[x, y, conf], ...].
    """
    def pt(idx: int) -> Optional[Tuple[float, float]]:
        if idx >= len(kps):
            return None
        x, y, c = kps[idx]
        if c < kp_conf_thresh:
            return None
        return (float(x), float(y))

    l_sh, r_sh = pt(KP_L_SHOULDER), pt(KP_R_SHOULDER)
    l_el, r_el = pt(KP_L_ELBOW), pt(KP_R_ELBOW)
    l_wr, r_wr = pt(KP_L_WRIST), pt(KP_R_WRIST)
    l_hip, r_hip = pt(KP_L_HIP), pt(KP_R_HIP)
    l_kn, r_kn = pt(KP_L_KNEE), pt(KP_R_KNEE)
    l_an, r_an = pt(KP_L_ANKLE), pt(KP_R_ANKLE)
    nose = pt(KP_NOSE)

    joint_angles: Dict[str, Optional[float]] = {
        "leftElbow": _angle_deg(l_sh, l_el, l_wr) if (l_sh and l_el and l_wr) else None,
        "rightElbow": _angle_deg(r_sh, r_el, r_wr) if (r_sh and r_el and r_wr) else None,
        "leftKnee": _angle_deg(l_hip, l_kn, l_an) if (l_hip and l_kn and l_an) else None,
        "rightKnee": _angle_deg(r_hip, r_kn, r_an) if (r_hip and r_kn and r_an) else None,
        "leftHip": _angle_deg(l_sh, l_hip, l_kn) if (l_sh and l_hip and l_kn) else None,
        "rightHip": _angle_deg(r_sh, r_hip, r_kn) if (r_sh and r_hip and r_kn) else None,
    }

    torso_angle_deg: Optional[float] = None
    orientation = "unknown"
    neck = _midpoint(l_sh, r_sh) if (l_sh and r_sh) else None
    pelvis = _midpoint(l_hip, r_hip) if (l_hip and r_hip) else None

    if neck and pelvis:
        dx = neck[0] - pelvis[0]
        dy = pelvis[1] - neck[1]  # positive when upright (y grows downward)
        torso_angle_deg = round(math.degrees(math.atan2(abs(dx), max(1e-3, dy))), 1)
        shoulder_w = abs(r_sh[0] - l_sh[0]) if (l_sh and r_sh) else 0.0
        torso_h = max(1.0, math.hypot(dx, dy))
        orientation = "side_profile" if (shoulder_w / torso_h) < 0.35 else "frontal_or_rear"

    # Observable posture / gesture indicators
    posture = "unknown"
    activities: List[str] = []

    hands_raised = (
        (l_wr and l_sh and l_wr[1] < l_sh[1] - 12)
        or (r_wr and r_sh and r_wr[1] < r_sh[1] - 12)
    )
    if hands_raised:
        activities.append("Raising hands")

    if torso_angle_deg is not None:
        if torso_angle_deg >= 58.0:
            posture = "lying_down"
            activities.append("Lying down")
        elif torso_angle_deg >= 32.0:
            posture = "bending"
            activities.append("Bending")
        else:
            knees = [a for a in (joint_angles["leftKnee"], joint_angles["rightKnee"]) if a is not None]
            hips = [a for a in (joint_angles["leftHip"], joint_angles["rightHip"]) if a is not None]
            if knees and min(knees) < 115.0:
                posture = "squatting_or_kneeling"
                activities.append("Squatting / Kneeling")
            elif hips and min(hips) < 120.0:
                posture = "sitting"
                activities.append("Sitting")
            else:
                posture = "standing"
                activities.append("Standing")

    # Stride proxy (horizontal distance between ankles normalized by torso length)
    stride_px = round(abs(l_an[0] - r_an[0]), 1) if (l_an and r_an) else None

    return {
        "head": list(nose) if nose else None,
        "neck": list(neck) if neck else None,
        "pelvis": list(pelvis) if pelvis else None,
        "torsoAngleDeg": torso_angle_deg,
        "orientation": orientation,
        "posture": posture,
        "jointAngles": joint_angles,
        "stridePx": stride_px,
        "activities": activities,
        "handsRaised": bool(hands_raised),
    }


class PoseAnalyzer:
    """Optional YOLOv8-Pose wrapper with graceful `weights_missing` fallback."""

    def __init__(
        self,
        model_path: str = "ai_engine/models/yolov8n-pose.pt",
        conf_thresh: float = 0.40,
        imgsz: int = 384,
        async_init: bool = False,
    ):
        self.model_path = model_path
        self.conf_thresh = float(conf_thresh)
        self.imgsz = imgsz
        self.model = None
        self.is_loaded = False
        self.status = "weights_missing"
        self._lock = threading.Lock()
        self._ankle_history: Dict[int, deque] = {}
        self._step_counts: Dict[int, int] = {}

        if async_init:
            threading.Thread(target=self._init_model, daemon=True).start()
        else:
            self._init_model()

    def _resolve_path(self) -> Optional[str]:
        ai_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        root_dir = os.path.abspath(os.path.join(ai_dir, ".."))
        base = os.path.basename(self.model_path)
        for p in [
            self.model_path,
            os.path.join(os.getcwd(), self.model_path),
            os.path.join(ai_dir, "models", base),
            os.path.join(root_dir, self.model_path),
        ]:
            if p and os.path.isfile(p):
                return os.path.abspath(p)
        return None

    def _init_model(self):
        resolved = self._resolve_path()
        if not resolved:
            with self._lock:
                self.model = None
                self.is_loaded = False
                self.status = "weights_missing"
            return
        try:
            from ultralytics import YOLO
            loaded = YOLO(resolved)
            with self._lock:
                self.model = loaded
                self.model_path = resolved
                self.is_loaded = True
                self.status = "ready"
            logger.info(f"YOLOv8-Pose loaded from {resolved}")
        except Exception as exc:
            logger.warning(f"Could not load pose model '{resolved}': {exc}")
            with self._lock:
                self.model = None
                self.is_loaded = False
                self.status = "failed"

    def get_status_info(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "status": self.status,
                "loaded": self.is_loaded,
                "modelPath": self.model_path if self.is_loaded else None,
            }

    def estimate(self, frame, kp_conf_thresh: float = 0.30) -> List[Dict[str, Any]]:
        if not self.is_loaded or self.model is None or frame is None:
            return []
        poses: List[Dict[str, Any]] = []
        try:
            import torch
            with torch.no_grad():
                results = self.model(frame, imgsz=self.imgsz, conf=self.conf_thresh, verbose=False)
                for res in results:
                    if res.keypoints is None or res.boxes is None:
                        continue
                    kps_xy = res.keypoints.xy.cpu().numpy()
                    kps_conf = res.keypoints.conf.cpu().numpy() if res.keypoints.conf is not None else None
                    boxes_xyxy = res.boxes.xyxy.cpu().numpy()
                    boxes_conf = res.boxes.conf.cpu().numpy()
                    for idx in range(len(kps_xy)):
                        kps_list = []
                        for j in range(len(kps_xy[idx])):
                            c = float(kps_conf[idx][j]) if kps_conf is not None else 1.0
                            kps_list.append([round(float(kps_xy[idx][j][0]), 1), round(float(kps_xy[idx][j][1]), 1), round(c, 3)])
                        bbox = [int(v) for v in boxes_xyxy[idx]]
                        analysis = analyze_keypoints(kps_list, kp_conf_thresh=kp_conf_thresh)
                        poses.append({
                            "bbox": bbox,
                            "confidence": round(float(boxes_conf[idx]), 3),
                            "keypoints": kps_list,
                            **analysis,
                        })
        except Exception as exc:
            logger.error(f"Pose inference error: {exc}")
        return poses

    def annotate_frame(self, frame, poses: List[Dict[str, Any]], kp_conf_thresh: float = 0.30):
        try:
            import cv2
        except ImportError:
            return frame
        if frame is None or not poses:
            return frame
        for p in poses:
            kps = p.get("keypoints", [])
            for a, b in SKELETON_EDGES:
                if a < len(kps) and b < len(kps) and kps[a][2] >= kp_conf_thresh and kps[b][2] >= kp_conf_thresh:
                    cv2.line(frame, (int(kps[a][0]), int(kps[a][1])), (int(kps[b][0]), int(kps[b][1])), (255, 220, 0), 2, cv2.LINE_AA)
            for x, y, c in kps:
                if c >= kp_conf_thresh:
                    cv2.circle(frame, (int(x), int(y)), 3, (0, 255, 180), -1)
            bx1, by1 = p["bbox"][0], p["bbox"][1]
            posture = p.get("posture", "")
            if posture and posture != "unknown":
                cv2.putText(frame, posture.upper(), (bx1, max(14, by1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 220, 0), 1, cv2.LINE_AA)
        return frame
