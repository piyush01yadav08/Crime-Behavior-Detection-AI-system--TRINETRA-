"""
Fire & Smoke Detection Module for TRINETRA AI.

Two-tier honest design:
1. Optional custom YOLOv8 weights (`ai_engine/models/fire_smoke.pt`) trained on fire/smoke.
2. Optional EXPERIMENTAL HSV color/area heuristic (OFF by default unless explicitly enabled).
   Heuristic results are always marked `experimental=True` and `requiresVerification=True`.
"""
import logging
import os
import threading
from typing import Any, Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)


class FireSmokeDetector:
    def __init__(
        self,
        model_path: str = "ai_engine/models/fire_smoke.pt",
        conf_thresh: float = 0.45,
        enable_experimental_heuristic: bool = False,
        async_init: bool = False,
    ):
        self.model_path = model_path
        self.conf_thresh = float(conf_thresh)
        self.enable_experimental_heuristic = bool(enable_experimental_heuristic)
        self.model = None
        self.is_custom_loaded = False
        self.status = "experimental_disabled" if not self.enable_experimental_heuristic else "experimental_heuristic"
        self._lock = threading.Lock()

        if async_init:
            threading.Thread(target=self._init_model, daemon=True).start()
        else:
            self._init_model()

    def _resolve_path(self) -> Optional[str]:
        if not self.model_path:
            return None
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
                self.is_custom_loaded = False
                self.status = "experimental_heuristic" if self.enable_experimental_heuristic else "weights_missing"
            return
        try:
            from ultralytics import YOLO
            loaded = YOLO(resolved)
            with self._lock:
                self.model = loaded
                self.model_path = resolved
                self.is_custom_loaded = True
                self.status = "custom_ready"
            logger.info(f"Custom fire/smoke model loaded from {resolved}")
        except Exception as exc:
            logger.warning(f"Failed to load fire/smoke model '{resolved}': {exc}")
            with self._lock:
                self.model = None
                self.is_custom_loaded = False
                self.status = "weights_missing"

    def get_status_info(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "status": self.status,
                "customModelLoaded": self.is_custom_loaded,
                "experimentalHeuristicEnabled": self.enable_experimental_heuristic,
                "modelPath": self.model_path if self.is_custom_loaded else None,
            }

    def detect(self, frame) -> Dict[str, Any]:
        detections: List[Dict[str, Any]] = []
        if frame is None:
            return {"fireDetected": False, "smokeDetected": False, "detections": [], "mode": self.status}

        # Tier 1: Custom YOLOv8 fire/smoke model
        if self.is_custom_loaded and self.model is not None:
            try:
                import torch
                with torch.no_grad():
                    results = self.model(frame, conf=self.conf_thresh, verbose=False)
                    for res in results:
                        boxes = getattr(res, "boxes", None)
                        if boxes is None:
                            continue
                        for box in boxes:
                            cls_idx = int(box.cls[0].item())
                            label = str(self.model.names.get(cls_idx, "fire")).lower()
                            conf = float(box.conf[0].item())
                            if conf < self.conf_thresh:
                                continue
                            coords = box.xyxy[0].cpu().numpy()
                            detections.append({
                                "label": label,
                                "confidence": round(conf, 3),
                                "bbox": [int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])],
                                "experimental": False,
                                "requiresVerification": True,
                            })
            except Exception as exc:
                logger.error(f"Fire/smoke model inference error: {exc}")

        # Tier 2: Optional EXPERIMENTAL HSV heuristic (only when explicitly enabled and no custom model)
        elif self.enable_experimental_heuristic:
            try:
                import cv2
                hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
                # Warm bright orange/yellow flame mask
                lower = np.array([5, 160, 200], dtype=np.uint8)
                upper = np.array([35, 255, 255], dtype=np.uint8)
                mask = cv2.inRange(hsv, lower, upper)
                flame_ratio = float(np.count_nonzero(mask)) / float(max(1, mask.size))
                if flame_ratio >= 0.025:
                    detections.append({
                        "label": "fire_color_indicator",
                        "confidence": round(min(0.60, flame_ratio * 6.0), 3),
                        "areaRatio": round(flame_ratio, 4),
                        "experimental": True,
                        "requiresVerification": True,
                    })
                # Low-saturation hazy smoke ratio
                s_chan = hsv[..., 1]
                v_chan = hsv[..., 2]
                smoke_mask = (s_chan < 35) & (v_chan > 165) & (v_chan < 240)
                smoke_ratio = float(np.count_nonzero(smoke_mask)) / float(max(1, smoke_mask.size))
                if smoke_ratio >= 0.35:
                    detections.append({
                        "label": "smoke_haze_indicator",
                        "confidence": round(min(0.45, smoke_ratio * 0.8), 3),
                        "areaRatio": round(smoke_ratio, 4),
                        "experimental": True,
                        "requiresVerification": True,
                    })
            except Exception as exc:
                logger.debug(f"Experimental fire heuristic error: {exc}")

        fire = any("fire" in d["label"] or "flame" in d["label"] for d in detections)
        smoke = any("smoke" in d["label"] for d in detections)
        return {
            "fireDetected": fire,
            "smokeDetected": smoke,
            "detections": detections,
            "mode": self.status,
            "experimental": not self.is_custom_loaded and self.enable_experimental_heuristic,
            "requiresVerification": True,
        }
