"""
Uploaded Image & Video Multi-Module Analysis Service for TRINETRA AI.

Runs an isolated, stateless analysis pass over uploaded images or videos
(never polluting live camera contexts) and returns structured detections,
crowd/vehicle/object/pose/anomaly summaries, an event timeline, and an
annotated JPEG preview frame.
"""
import base64
import logging
import os
import tempfile
import time
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from ai_engine.anomaly.anomaly_engine import AnomalyEngine
from ai_engine.behavior.behavior_analyzer import BehaviorAnalyzer
from ai_engine.behavior.loitering_detector import LoiteringDetector
from ai_engine.crowd.crowd_analyzer import CrowdAnalyzer
from ai_engine.objects.object_interaction import ObjectInteractionAnalyzer
from ai_engine.tracking.tracker import PersonTracker
from ai_engine.vehicle.vehicle_analyzer import VehicleAnalyzer

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
MAX_MEDIA_BYTES = 100 * 1024 * 1024  # 100 MB


def _encode_preview_b64(frame: np.ndarray, max_width: int = 800) -> str:
    h, w = frame.shape[:2]
    if w > max_width:
        scale = max_width / float(w)
        frame = cv2.resize(frame, (max_width, int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _draw_detections(frame: np.ndarray, detections: List[Dict[str, Any]], tracks: List[Dict[str, Any]] = None) -> np.ndarray:
    canvas = frame.copy()
    color_map = {
        "person": (0, 255, 140),
        "vehicle": (255, 190, 0),
        "weapon": (0, 0, 255),
        "bag": (0, 165, 255),
        "animal": (200, 120, 255),
        "item": (255, 230, 80),
        "traffic": (0, 230, 255),
        "furniture": (160, 160, 160),
    }
    for det in detections:
        x1, y1, x2, y2 = det["bbox"]
        cat = det.get("category", "object")
        color = color_map.get(cat, (220, 220, 220))
        label = f"{det.get('label', cat)} {int(det.get('confidence', 0) * 100)}%"
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        cv2.rectangle(canvas, (x1, max(0, y1 - 18)), (x1 + tw + 6, max(18, y1)), color, -1)
        cv2.putText(canvas, label, (x1 + 3, max(13, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
    for t in tracks or []:
        x1, y1 = t["bbox"][0], t["bbox"][1]
        cv2.putText(canvas, f"ID:{t['track_id']}", (x1, min(canvas.shape[0] - 4, t["bbox"][3] + 13)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1, cv2.LINE_AA)
    return canvas


def _analyze_single_frame(
    frame: np.ndarray,
    ai_service,
    tracker: PersonTracker,
    loitering: LoiteringDetector,
    behavior: BehaviorAnalyzer,
    crowd: CrowdAnalyzer,
    vehicle: VehicleAnalyzer,
    obj_analyzer: ObjectInteractionAnalyzer,
    anomaly: AnomalyEngine,
) -> Tuple[Dict[str, Any], np.ndarray]:
    cfg = ai_service.config
    h, w = frame.shape[:2]
    frame_size = (w, h)

    detections = ai_service.detector.detect(frame) if (cfg.is_enabled("object_detection") and ai_service.detector.is_loaded) else []
    persons = [d for d in detections if d.get("category") == "person"]
    vehicles = [d for d in detections if d.get("category") == "vehicle"]
    coco_weapons = [d for d in detections if d.get("category") == "weapon"]
    items_and_bags = [d for d in detections if d.get("category") in ("bag", "item")]

    tracks = tracker.update(persons) if cfg.is_enabled("tracking") else []
    weapons = ai_service.weapon_detector.detect(frame, coco_weapons=coco_weapons, tracks=tracks, camera_id="UPLOAD") if cfg.is_enabled("weapon_detection") else []
    loit_res = loitering.update(tracks) if cfg.is_enabled("loitering") else []
    beh_events = behavior.update(tracks, camera_id="UPLOAD", frame_size=frame_size) if cfg.is_enabled("behavior") else []
    crowd_res = crowd.update(tracks, frame=frame, frame_size=frame_size, enable_optical_flow=cfg.enable_optical_flow) if cfg.is_enabled("crowd_analysis") else {"count": len(tracks)}
    veh_res = vehicle.update(vehicles, frame_size=frame_size) if cfg.is_enabled("vehicle_analysis") else {"activeCount": len(vehicles), "events": []}
    obj_res = obj_analyzer.update(items_and_bags, tracks, frame_size=frame_size) if cfg.is_enabled("object_interaction") else {"trackedObjectCount": len(items_and_bags), "events": []}
    poses = ai_service.pose_analyzer.estimate(frame) if (cfg.is_enabled("pose_estimation") and ai_service.pose_analyzer.is_loaded) else []
    fire_res = ai_service.fire_smoke_detector.detect(frame) if cfg.is_enabled("fire_smoke_detection") else {"fireDetected": False, "smokeDetected": False, "detections": []}

    observed = [e.get("behavior", e.get("type", "event")) for e in beh_events]
    if weapons:
        observed.append("Weapon Detected")
    if fire_res.get("fireDetected"):
        observed.append("Fire indicator")
    if fire_res.get("smokeDetected"):
        observed.append("Smoke indicator")

    anom_res = anomaly.update(
        person_count=len(persons),
        vehicle_count=len(vehicles),
        crowd_speed=float(crowd_res.get("avgSpeedPxPerSec", 0.0)),
        motion_energy=float(crowd_res.get("opticalFlowEnergy", 0.0)),
        frame=frame,
        observed_events=observed,
    ) if cfg.is_enabled("anomaly_detection") else {"anomalies": [], "observedEvents": observed}

    category_counts: Dict[str, int] = {}
    for d in detections:
        c = d.get("category", "object")
        category_counts[c] = category_counts.get(c, 0) + 1

    annotated = _draw_detections(frame, detections, tracks)
    if poses:
        annotated = ai_service.pose_analyzer.annotate_frame(annotated, poses)

    summary = {
        "resolution": [w, h],
        "detectorLoaded": ai_service.detector.is_loaded,
        "detectorStatus": ai_service.detector.status,
        "totalDetections": len(detections),
        "categoryCounts": category_counts,
        "detections": detections[:80],
        "weapons": weapons,
        "poses": poses,
        "crowd": crowd_res,
        "vehicles": veh_res,
        "objects": obj_res,
        "fireSmoke": fire_res,
        "behaviorEvents": beh_events,
        "loiteringCount": sum(1 for r in loit_res if r.get("is_loitering")),
        "anomaly": anom_res,
    }
    return summary, annotated


def analyze_uploaded_media(uploaded_file, ai_service, max_video_frames: int = 20) -> Tuple[bool, Dict[str, Any], int]:
    filename = str(getattr(uploaded_file, "name", "") or "")
    ext = os.path.splitext(filename)[1].lower()
    size = getattr(uploaded_file, "size", 0) or 0

    if ext not in IMAGE_EXTS and ext not in VIDEO_EXTS:
        return False, {"error": f"Unsupported file type '{ext}'. Upload an image ({sorted(IMAGE_EXTS)}) or video ({sorted(VIDEO_EXTS)})."}, 400
    if size > MAX_MEDIA_BYTES:
        return False, {"error": f"File exceeds {MAX_MEDIA_BYTES // (1024 * 1024)} MB limit."}, 400

    tracker = PersonTracker()
    loitering = LoiteringDetector(occlusion_gap_threshold=1.5)
    behavior = BehaviorAnalyzer()
    crowd = CrowdAnalyzer()
    vehicle = VehicleAnalyzer()
    obj_analyzer = ObjectInteractionAnalyzer()
    anomaly = AnomalyEngine()

    t0 = time.perf_counter()

    if ext in IMAGE_EXTS:
        raw = uploaded_file.read()
        arr = np.frombuffer(raw, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return False, {"error": "Could not decode image file."}, 400

        summary, annotated = _analyze_single_frame(
            frame, ai_service, tracker, loitering, behavior, crowd, vehicle, obj_analyzer, anomaly
        )
        return True, {
            "mediaType": "image",
            "filename": filename,
            "processingMs": round((time.perf_counter() - t0) * 1000, 1),
            "framesAnalyzed": 1,
            "summary": summary,
            "timeline": [],
            "previewImageBase64": _encode_preview_b64(annotated),
        }, 200

    # Video analysis using temporary file (always deleted)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp_path = tmp.name
            for chunk in uploaded_file.chunks():
                tmp.write(chunk)

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            return False, {"error": "Could not open uploaded video file."}, 400

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        step = max(1, total_frames // max_video_frames) if total_frames > 0 else 10

        analyzed = 0
        frame_idx = 0
        timeline: List[Dict[str, Any]] = []
        agg_categories: Dict[str, int] = {}
        best_preview = None
        best_det_count = -1
        last_summary = None

        while analyzed < max_video_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if frame_idx % step == 0:
                summary, annotated = _analyze_single_frame(
                    frame, ai_service, tracker, loitering, behavior, crowd, vehicle, obj_analyzer, anomaly
                )
                last_summary = summary
                analyzed += 1

                for cat, cnt in summary["categoryCounts"].items():
                    agg_categories[cat] = max(agg_categories.get(cat, 0), cnt)

                ts_sec = round(frame_idx / max(1.0, fps), 2)
                events_here = []
                for be in summary["behaviorEvents"]:
                    events_here.append(be.get("behavior", "behavior"))
                for w_det in summary["weapons"]:
                    events_here.append(f"Weapon: {w_det.get('label')}")
                for oe in summary["objects"].get("events", []):
                    events_here.append(oe.get("type", "object_event"))
                for ve in summary["vehicles"].get("events", []):
                    events_here.append(ve.get("type", "vehicle_event"))
                for an in summary["anomaly"].get("anomalies", []):
                    events_here.append(an.get("kind", "anomaly"))
                if events_here:
                    timeline.append({"timeSec": ts_sec, "frameIndex": frame_idx, "events": events_here})

                if summary["totalDetections"] > best_det_count:
                    best_det_count = summary["totalDetections"]
                    best_preview = annotated
            frame_idx += 1

        cap.release()

        if analyzed == 0:
            return False, {"error": "No readable frames found in uploaded video."}, 400

        return True, {
            "mediaType": "video",
            "filename": filename,
            "processingMs": round((time.perf_counter() - t0) * 1000, 1),
            "totalVideoFrames": total_frames,
            "videoFps": round(fps, 1),
            "framesAnalyzed": analyzed,
            "peakCategoryCounts": agg_categories,
            "summary": last_summary,
            "timeline": timeline,
            "previewImageBase64": _encode_preview_b64(best_preview) if best_preview is not None else "",
        }, 200
    except Exception as exc:
        logger.error(f"Media analysis failed: {exc}")
        return False, {"error": f"Video analysis failed: {exc}"}, 500
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
