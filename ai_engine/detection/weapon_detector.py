"""
Weapon Detection Module for TRINETRA AI.

Two-tier detection strategy (honest, zero faked results):
1. Out-of-the-box COCO weapon-like objects from the shared YOLOv8s detector
   (`knife`, `baseball bat`, `scissors`). Standard COCO weights do NOT include firearms.
2. Optional custom-trained YOLO weapon weights (e.g. `ai_engine/models/weapons.pt`
   trained on handguns/rifles/knives) configured via `WEAPON_MODEL_PATH`.
   When custom weights are not installed, firearm detection is clearly reported as
   unavailable (`mode="coco_only"`) rather than simulated.
"""
import os
import time
import logging
import threading
from typing import List, Dict, Any, Optional

from ..utils.constants import BEHAVIOR_WEAPON

logger = logging.getLogger(__name__)

CUSTOM_WEAPON_LABELS = {
    "gun", "pistol", "handgun", "rifle", "shotgun", "firearm",
    "knife", "dagger", "machete", "sword", "axe", "baseball bat",
    "scissors", "weapon",
}


class WeaponDetector:
    def __init__(
        self,
        model_path: str = "",
        conf_thresh: float = 0.55,
        imgsz: Any = (384, 640),
        cooldown_seconds: float = 15.0,
        async_init: bool = False,
    ):
        self.model_path = (model_path or "").strip()
        self.conf_thresh = float(conf_thresh)
        self.imgsz = imgsz
        self.cooldown_seconds = float(cooldown_seconds)
        self.model = None
        self.is_custom_loaded = False
        self.status = "coco_only"
        self.on_weapon_alert = None  # Callback (event_dict) -> None

        self._lock = threading.Lock()
        self._init_thread = None
        self._cooldowns: Dict[str, float] = {}
        self._custom_classes: List[str] = []

        if self.model_path:
            if async_init:
                self._init_thread = threading.Thread(target=self._init_custom_model, daemon=True)
                self._init_thread.start()
            else:
                self._init_custom_model()

    def reload(self, model_path: Optional[str] = None, conf_thresh: Optional[float] = None) -> Dict[str, Any]:
        """Synchronously reloads custom weapon weights without restarting the server."""
        with self._lock:
            if model_path is not None:
                self.model_path = (model_path or "").strip()
            if conf_thresh is not None:
                self.conf_thresh = float(conf_thresh)
        if not self.model_path:
            with self._lock:
                self.model = None
                self.is_custom_loaded = False
                self.status = "coco_only"
                self._custom_classes = []
            return self.get_status_info()
        self._init_custom_model()
        return self.get_status_info()

    def _resolve_model_path(self) -> Optional[str]:
        if not self.model_path:
            return None
        ai_engine_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        project_root = os.path.abspath(os.path.join(ai_engine_dir, ".."))
        basename = os.path.basename(self.model_path)
        candidates = [
            self.model_path,
            os.path.join(os.getcwd(), self.model_path),
            os.path.join(ai_engine_dir, "models", basename),
            os.path.join(project_root, self.model_path),
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                return os.path.abspath(path)
        return None

    def _init_custom_model(self):
        resolved = self._resolve_model_path()
        if not resolved:
            logger.info(
                f"Custom weapon model '{self.model_path}' not found on disk. "
                "Using COCO weapon-class detection only (knife, baseball bat, scissors)."
            )
            with self._lock:
                self.status = "coco_only"
                self.is_custom_loaded = False
            return

        try:
            from ultralytics import YOLO
            loaded = YOLO(resolved)
            names_raw = getattr(loaded, "names", {}) or {}
            if isinstance(names_raw, dict):
                custom_classes = [str(v) for _, v in sorted(names_raw.items())]
            elif isinstance(names_raw, (list, tuple)):
                custom_classes = [str(v) for v in names_raw]
            else:
                custom_classes = []
            with self._lock:
                self.model = loaded
                self.model_path = resolved
                self.is_custom_loaded = True
                self.status = "custom_ready"
                self._custom_classes = custom_classes
            logger.info(f"Custom weapon detector loaded from {resolved}")
        except Exception as exc:
            logger.warning(f"Failed to load custom weapon model '{resolved}': {exc}. Using COCO-only mode.")
            with self._lock:
                self.model = None
                self.is_custom_loaded = False
                self.status = "coco_only"
                self._custom_classes = []

    def get_status_info(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "status": self.status,
                "customModelLoaded": self.is_custom_loaded,
                "modelPath": self.model_path if self.is_custom_loaded else None,
                "confidenceThreshold": self.conf_thresh,
                "supportedCocoClasses": ["knife", "baseball bat", "scissors"],
                "customClasses": list(self._custom_classes),
                "firearmDetectionAvailable": self.is_custom_loaded,
            }

    @staticmethod
    def _iou(box_a: List[int], box_b: List[int]) -> float:
        x_a = max(box_a[0], box_b[0])
        y_a = max(box_a[1], box_b[1])
        x_b = min(box_a[2], box_b[2])
        y_b = min(box_a[3], box_b[3])
        inter = max(0, x_b - x_a) * max(0, y_b - y_a)
        if inter == 0:
            return 0.0
        area_a = max(1, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
        area_b = max(1, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
        return inter / float(area_a + area_b - inter)

    def detect(
        self,
        frame,
        coco_weapons: Optional[List[Dict[str, Any]]] = None,
        tracks: Optional[List[Dict[str, Any]]] = None,
        camera_id: str = "CAM-02",
    ) -> List[Dict[str, Any]]:
        """
        Merges COCO weapon-class detections with optional custom weapon model predictions,
        associates nearby tracked persons, and emits cooldown-protected CRITICAL alerts.
        """
        results: List[Dict[str, Any]] = []
        for det in coco_weapons or []:
            if float(det.get("confidence", 0.0)) >= self.conf_thresh:
                results.append(dict(det))

        if self.is_custom_loaded and self.model is not None and frame is not None:
            try:
                import torch
                with torch.no_grad():
                    preds = self.model(
                        frame,
                        imgsz=self.imgsz,
                        conf=self.conf_thresh,
                        verbose=False,
                    )
                    for pred in preds:
                        boxes = getattr(pred, "boxes", None)
                        if boxes is None:
                            continue
                        for box in boxes:
                            cls_idx = int(box.cls[0].item())
                            raw_label = str(self.model.names.get(cls_idx, "weapon")).lower().strip()
                            conf = float(box.conf[0].item())
                            if conf < self.conf_thresh:
                                continue
                            # Accept any label from a dedicated custom weapon model
                            coords = box.xyxy[0].cpu().numpy()
                            bbox = [int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])]
                            # Deduplicate overlapping detections with COCO boxes
                            if any(self._iou(bbox, existing["bbox"]) > 0.45 for existing in results):
                                continue
                            results.append({
                                "bbox": bbox,
                                "confidence": round(conf, 3),
                                "label": raw_label if raw_label in CUSTOM_WEAPON_LABELS else f"weapon:{raw_label}",
                                "category": "weapon",
                                "source": "custom",
                            })
            except Exception as exc:
                logger.error(f"Error during custom weapon inference: {exc}")

        if not results:
            return []

        now = time.time()
        for w_det in results:
            owner_id = self._associate_person(w_det["bbox"], tracks or [])
            if owner_id is not None:
                w_det["associated_track_id"] = owner_id

            alert_key = f"{camera_id}_weapon_{w_det['label']}_{owner_id or 'unlinked'}"
            if now - self._cooldowns.get(alert_key, 0.0) > self.cooldown_seconds:
                self._cooldowns[alert_key] = now
                person_label = f"TRK-{owner_id}" if owner_id is not None else "TRK-UNKNOWN"
                event = {
                    "behavior": BEHAVIOR_WEAPON,
                    "severity": "CRITICAL",
                    "riskScore": 96 if w_det.get("source") == "custom" else 89,
                    "confidence": float(w_det["confidence"]),
                    "camera": camera_id,
                    "personId": person_label,
                    "weaponLabel": w_det["label"],
                    "bbox": w_det["bbox"],
                    "description": (
                        f"Potential weapon ({w_det['label']}) detected at "
                        f"{w_det['confidence'] * 100:.0f}% confidence"
                        + (f" near subject {person_label}." if owner_id is not None else ".")
                    ),
                    "recommendedAction": (
                        "Immediate security dispatch required. Verify live feed and initiate lockdown protocol if confirmed."
                    ),
                    "tags": ["Weapon Alert", "Critical Incident", w_det["label"].title()],
                }
                if callable(self.on_weapon_alert):
                    self.on_weapon_alert(event)

        return results

    def _associate_person(self, weapon_bbox: List[int], tracks: List[Dict[str, Any]]) -> Optional[int]:
        """Links a detected weapon box to the closest overlapping/nearby tracked person."""
        wx = (weapon_bbox[0] + weapon_bbox[2]) / 2.0
        wy = (weapon_bbox[1] + weapon_bbox[3]) / 2.0
        best_id = None
        best_dist = float("inf")
        for trk in tracks:
            bx1, by1, bx2, by2 = trk.get("bbox", [0, 0, 0, 0])
            pad = 35
            if (bx1 - pad) <= wx <= (bx2 + pad) and (by1 - pad) <= wy <= (by2 + pad):
                cx = (bx1 + bx2) / 2.0
                cy = (by1 + by2) / 2.0
                dist = ((wx - cx) ** 2 + (wy - cy) ** 2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_id = trk.get("track_id")
        return best_id

    @staticmethod
    def annotate_frame(frame, weapon_detections: List[Dict[str, Any]]) -> Any:
        try:
            import cv2
        except ImportError:
            return frame

        if frame is None or not weapon_detections:
            return frame

        for w in weapon_detections:
            x1, y1, x2, y2 = w["bbox"]
            label = f"WEAPON: {str(w.get('label', 'weapon')).upper()} {int(w.get('confidence', 0) * 100)}%"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
            (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 2)
            cv2.rectangle(frame, (x1, max(0, y1 - 22)), (x1 + tw + 8, max(22, y1)), (0, 0, 200), -1)
            cv2.putText(
                frame,
                label,
                (x1 + 4, max(16, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        return frame
