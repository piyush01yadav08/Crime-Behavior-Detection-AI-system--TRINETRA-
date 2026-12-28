import os
import logging
import threading
from typing import List, Dict, Any, Tuple

logger = logging.getLogger(__name__)

VEHICLE_LABELS = {"bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck"}
PERSON_LABELS = {"person"}
ANIMAL_LABELS = {"bird", "cat", "dog", "horse", "sheep", "cow"}
BAG_LABELS = {"backpack", "handbag", "suitcase"}
ITEM_LABELS = {"bottle", "tv", "laptop", "mouse", "keyboard", "cell phone"}
FURNITURE_LABELS = {"chair", "couch", "bed", "dining table"}
TRAFFIC_LABELS = {"traffic light", "stop sign"}
WEAPON_LABELS = {"knife", "baseball bat", "scissors", "gun", "pistol", "rifle", "firearm", "weapon", "machete", "sword"}

# Core indices (always enabled by default for speed on CPU)
CORE_CLASS_INDICES = [0, 1, 2, 3, 5, 7, 34, 43, 76]
# Extended real COCO indices (all natively supported by YOLOv8 COCO weights)
EXTENDED_CLASS_INDICES = [
    0, 1, 2, 3, 4, 5, 6, 7,           # person + vehicles (incl. airplane, train)
    9, 11,                             # traffic light, stop sign
    14, 15, 16, 17, 18, 19,            # animals
    24, 26, 28,                        # backpack, handbag, suitcase
    34, 43, 76,                        # baseball bat, knife, scissors
    39, 62, 63, 64, 66, 67,            # bottle, tv, laptop, mouse, keyboard, cell phone
    56, 57, 59, 60,                    # chair, couch, bed, dining table
]
TARGET_CLASS_INDICES = CORE_CLASS_INDICES


def classify_coco_label(label: str) -> str:
    if label in PERSON_LABELS:
        return "person"
    if label in VEHICLE_LABELS:
        return "vehicle"
    if label in WEAPON_LABELS:
        return "weapon"
    if label in BAG_LABELS:
        return "bag"
    if label in ANIMAL_LABELS:
        return "animal"
    if label in ITEM_LABELS:
        return "item"
    if label in TRAFFIC_LABELS:
        return "traffic"
    if label in FURNITURE_LABELS:
        return "furniture"
    return "object"

class HumanDetector:
    def __init__(
        self,
        model_path: str = "ai_engine/models/yolov8s.pt",
        conf_thresh: float = 0.40,
        imgsz: Any = (384, 640),
        async_init: bool = False,
        extended_classes: bool = True,
    ):
        self.model_path = model_path
        self.conf_thresh = conf_thresh
        self.imgsz = imgsz
        self.extended_classes = extended_classes
        self.class_indices = EXTENDED_CLASS_INDICES if extended_classes else CORE_CLASS_INDICES
        self.model = None
        self.is_loaded = False
        self.status = "uninitialized"
        self._init_thread = None
        self._lock = threading.Lock()

        if async_init:
            self.start_background_init()
        else:
            self._init_model()

    def reload(self, model_path: str = None, conf_thresh: float = None, imgsz: Any = None, extended_classes: bool = None):
        """Hot-reloads detector weights or updates runtime inference settings."""
        with self._lock:
            if conf_thresh is not None:
                self.conf_thresh = float(conf_thresh)
            if imgsz is not None:
                self.imgsz = imgsz
            if extended_classes is not None:
                self.extended_classes = bool(extended_classes)
                self.class_indices = EXTENDED_CLASS_INDICES if self.extended_classes else CORE_CLASS_INDICES
            needs_reload = model_path is not None and os.path.abspath(model_path) != os.path.abspath(self.model_path)
            if model_path is not None:
                self.model_path = model_path
        if needs_reload:
            self._init_model()

    def start_background_init(self):
        """Starts asynchronous model loading and warm-up in a background thread."""
        with self._lock:
            if self._init_thread is None or not self._init_thread.is_alive():
                self.status = "loading"
                self._init_thread = threading.Thread(target=self._init_model, daemon=True)
                self._init_thread.start()

    def wait_until_loaded(self, timeout: float = 10.0) -> bool:
        """Optional helper to wait for background initialization."""
        if self._init_thread and self._init_thread.is_alive():
            self._init_thread.join(timeout=timeout)
        return self.is_loaded

    def _init_model(self):
        try:
            self.status = "loading"
            # Deterministically resolve model path across working directories
            resolved_path = None
            basename = os.path.basename(self.model_path)
            ai_engine_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            project_root = os.path.abspath(os.path.join(ai_engine_dir, ".."))
            models_dir = os.path.join(ai_engine_dir, "models")
            candidates = [
                self.model_path,
                os.path.join(os.getcwd(), self.model_path),
                os.path.join(models_dir, basename),
                os.path.join(project_root, self.model_path),
                os.path.join(project_root, basename),
            ]
            for candidate in candidates:
                if candidate and os.path.exists(candidate):
                    resolved_path = os.path.abspath(candidate)
                    break

            if resolved_path is None:
                logger.error(
                    f"YOLO model weights not found on disk (searched: {candidates}). "
                    f"Automatic network download is disabled to avoid side-effects. Running in fallback mode."
                )
                self.model = None
                self.is_loaded = False
                self.status = "failed"
                return

            self.model_path = resolved_path
            from ultralytics import YOLO
            import torch
            import numpy as np

            # Tune PyTorch CPU thread count (6 threads optimal on 8P/12T architecture to avoid hyperthreading thrashing)
            cpu_cores = os.cpu_count() or 4
            torch.set_num_threads(min(6, cpu_cores))

            logger.info(f"Loading YOLO model from local path: {self.model_path}")
            loaded_model = YOLO(self.model_path)

            # Warm-up pass to construct PyTorch execution graph
            try:
                dummy_frame = np.zeros((360, 640, 3), dtype=np.uint8)
                _ = loaded_model(
                    dummy_frame,
                    imgsz=self.imgsz,
                    classes=TARGET_CLASS_INDICES,
                    verbose=False,
                )
            except Exception as w_err:
                logger.debug(f"Warm-up pass notice: {w_err}")

            with self._lock:
                self.model = loaded_model
                self.is_loaded = True
                self.status = "ready"
            logger.info("YOLO Human & Vehicle Detector initialized and warmed up successfully.")
        except Exception as e:
            logger.warning(f"Could not load ultralytics YOLO ({e}). Running in fallback mode.")
            with self._lock:
                self.model = None
                self.is_loaded = False
                self.status = "failed"

    def detect(self, frame) -> List[Dict[str, Any]]:
        """
        Detects humans and vehicles in the provided OpenCV BGR frame.
        Uses torch.no_grad() and filtered classes to eliminate redundant tensor operations.
        If model is still warming up in background, returns empty list immediately without blocking.
        """
        if not self.is_loaded or self.model is None or frame is None:
            return []

        detections = []
        try:
            import torch
            with torch.no_grad():
                results = self.model(
                    frame,
                    imgsz=self.imgsz,
                    classes=self.class_indices,
                    conf=self.conf_thresh,
                    verbose=False,
                )
                for result in results:
                    boxes = result.boxes
                    if boxes is None:
                        continue
                    for box in boxes:
                        cls_idx = int(box.cls[0].item())
                        label = self.model.names.get(cls_idx, "")
                        conf = float(box.conf[0].item())

                        if conf < self.conf_thresh:
                            continue

                        coords = box.xyxy[0].cpu().numpy()
                        x1, y1, x2, y2 = int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])
                        category = classify_coco_label(label)

                        if category == "weapon":
                            if conf >= max(self.conf_thresh, 0.50):
                                detections.append({
                                    "bbox": [x1, y1, x2, y2],
                                    "confidence": round(conf, 3),
                                    "label": label,
                                    "category": "weapon",
                                    "source": "coco",
                                })
                        else:
                            detections.append({
                                "bbox": [x1, y1, x2, y2],
                                "confidence": round(conf, 3),
                                "label": label,
                                "category": category,
                            })
                del results
            return detections
        except Exception as e:
            logger.error(f"Error during YOLO inference: {e}")
            return detections
