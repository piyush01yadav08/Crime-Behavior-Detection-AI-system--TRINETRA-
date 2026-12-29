"""
Central Modular AI Engine Configuration & Shop-PC Performance Presets.

Allows operators to:
- Switch between `lite` (CPU-friendly normal shop PC), `balanced`, and `accurate` presets.
- Enable or disable individual detection/analytics modules at runtime.
- Gate expensive inference with cheap OpenCV frame-diff motion detection when empty.
"""
import threading
from typing import Any, Dict, Tuple

import numpy as np

PERFORMANCE_PRESETS: Dict[str, Dict[str, Any]] = {
    "lite": {
        "label": "Shop Lite (Low CPU)",
        "description": "Best for normal shop PCs/laptops without a GPU. Uses YOLOv8n at 320px with motion-gated 4 FPS AI.",
        "modelFile": "yolov8n.pt",
        "imgsz": 320,
        "confThresh": 0.45,
        "maxAiFps": 4.0,
        "extendedClasses": False,
        "enableOpticalFlow": False,
        "motionGating": True,
        "loiteringOcclusionGap": 0.85,
    },
    "balanced": {
        "label": "Balanced (Default)",
        "description": "YOLOv8s at 384x640 with extended COCO categories and adaptive crowd/vehicle/object analytics.",
        "modelFile": "yolov8s.pt",
        "imgsz": (384, 640),
        "confThresh": 0.45,
        "maxAiFps": 10.0,
        "extendedClasses": True,
        "enableOpticalFlow": False,
        "motionGating": False,
        "loiteringOcclusionGap": 0.50,
    },
    "accurate": {
        "label": "High Accuracy (Strong PC / GPU)",
        "description": "YOLOv8s at full 640px, extended COCO classes, optical flow enabled, max AI FPS.",
        "modelFile": "yolov8s.pt",
        "imgsz": 640,
        "confThresh": 0.38,
        "maxAiFps": 25.0,
        "extendedClasses": True,
        "enableOpticalFlow": True,
        "motionGating": False,
        "loiteringOcclusionGap": 0.40,
    },
}

DEFAULT_MODULES: Dict[str, bool] = {
    "object_detection": True,
    "tracking": True,
    "weapon_detection": True,
    "loitering": False,             # Disabled by default; operator enables & sets dwell time in Settings
    "behavior": True,
    "zone_monitoring": True,
    "crowd_analysis": True,
    "vehicle_analysis": True,
    "object_interaction": True,
    "anomaly_detection": True,
    "pose_estimation": False,       # Optional; requires yolov8n-pose.pt on disk
    "fire_smoke_detection": False,  # Optional; uses fire_smoke.pt or opt-in experimental heuristic
}


def detect_frame_motion(prev_gray: np.ndarray, curr_frame: np.ndarray, min_ratio: float = 0.008) -> Tuple[bool, np.ndarray]:
    """
    Cheap downscaled frame-difference motion detector for CPU-saving gating.
    Returns (has_motion, next_gray_small).
    """
    import cv2

    small = cv2.resize(curr_frame, (160, 90), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    if prev_gray is None or prev_gray.shape != gray.shape:
        return True, gray
    diff = cv2.absdiff(prev_gray, gray)
    _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
    changed_ratio = float(np.count_nonzero(thresh)) / float(max(1, thresh.size))
    return changed_ratio >= min_ratio, gray


class AIEngineConfig:
    def __init__(self, preset: str = "balanced"):
        self._lock = threading.Lock()
        self.preset = preset if preset in PERFORMANCE_PRESETS else "balanced"
        self.modules: Dict[str, bool] = dict(DEFAULT_MODULES)
        self.experimental_fire_heuristic: bool = False
        self.conf_thresh: float = float(PERFORMANCE_PRESETS[self.preset]["confThresh"])
        self.max_ai_fps: float = float(PERFORMANCE_PRESETS[self.preset]["maxAiFps"])
        self.motion_gating: bool = bool(PERFORMANCE_PRESETS[self.preset]["motionGating"])
        self.enable_optical_flow: bool = bool(PERFORMANCE_PRESETS[self.preset]["enableOpticalFlow"])
        self.extended_classes: bool = bool(PERFORMANCE_PRESETS[self.preset]["extendedClasses"])

    def apply_preset(self, preset_name: str) -> Dict[str, Any]:
        if preset_name not in PERFORMANCE_PRESETS:
            raise ValueError(f"Unknown preset '{preset_name}'. Choose from {list(PERFORMANCE_PRESETS.keys())}.")
        p = PERFORMANCE_PRESETS[preset_name]
        with self._lock:
            self.preset = preset_name
            self.conf_thresh = float(p["confThresh"])
            self.max_ai_fps = float(p["maxAiFps"])
            self.motion_gating = bool(p["motionGating"])
            self.enable_optical_flow = bool(p["enableOpticalFlow"])
            self.extended_classes = bool(p["extendedClasses"])
        return dict(p)

    def update(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if "preset" in payload and payload["preset"] in PERFORMANCE_PRESETS:
            self.apply_preset(payload["preset"])
        with self._lock:
            if isinstance(payload.get("modules"), dict):
                for key, val in payload["modules"].items():
                    if key in self.modules:
                        self.modules[key] = bool(val)
            if "experimentalFireHeuristic" in payload:
                self.experimental_fire_heuristic = bool(payload["experimentalFireHeuristic"])
            if "confidenceThreshold" in payload:
                self.conf_thresh = max(0.15, min(0.95, float(payload["confidenceThreshold"])))
            if "maxAiFps" in payload:
                self.max_ai_fps = max(1.0, min(30.0, float(payload["maxAiFps"])))
            if "motionGating" in payload:
                self.motion_gating = bool(payload["motionGating"])
            if "enableOpticalFlow" in payload:
                self.enable_optical_flow = bool(payload["enableOpticalFlow"])
            if "extendedClasses" in payload:
                self.extended_classes = bool(payload["extendedClasses"])
        return self.to_dict()

    def is_enabled(self, module_name: str) -> bool:
        with self._lock:
            return bool(self.modules.get(module_name, False))

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            p = PERFORMANCE_PRESETS[self.preset]
            return {
                "preset": self.preset,
                "presetInfo": {
                    "label": p["label"],
                    "description": p["description"],
                    "modelFile": p["modelFile"],
                    "imgsz": list(p["imgsz"]) if isinstance(p["imgsz"], tuple) else p["imgsz"],
                    "loiteringOcclusionGap": p["loiteringOcclusionGap"],
                },
                "availablePresets": [
                    {"id": k, "label": v["label"], "description": v["description"], "modelFile": v["modelFile"]}
                    for k, v in PERFORMANCE_PRESETS.items()
                ],
                "modules": dict(self.modules),
                "confidenceThreshold": self.conf_thresh,
                "maxAiFps": self.max_ai_fps,
                "motionGating": self.motion_gating,
                "enableOpticalFlow": self.enable_optical_flow,
                "extendedClasses": self.extended_classes,
                "experimentalFireHeuristic": self.experimental_fire_heuristic,
            }
