"""
Vehicle Tracking & Traffic Movement Analyzer.

Reuses TRINETRA's 8-state Kalman + Hungarian IoU tracker independently from people
to track vehicles and detect observable traffic events:
- Persistent vehicle IDs, class labels & cumulative count
- Speed (px/s), acceleration, sudden braking & sudden stopping
- Wrong-way driving relative to an optional configured direction vector
- Stationary / possible illegal parking / abandonment dwell timer
- Potential collision indicator (bbox IoU overlap + sudden deceleration)
- Traffic density / congestion status
"""
import math
import time
from typing import Any, Dict, List, Optional, Tuple

from ..tracking.tracker import PersonTracker


class VehicleAnalyzer:
    def __init__(
        self,
        expected_direction: Optional[Tuple[float, float]] = None,
        stationary_seconds_thresh: float = 20.0,
        congestion_count_thresh: int = 6,
    ):
        self.tracker = PersonTracker(max_age=25, iou_thresh=0.25, high_thresh=0.40, low_thresh=0.10)
        self.expected_direction = expected_direction  # Optional unit-like (dx, dy)
        self.stationary_seconds_thresh = float(stationary_seconds_thresh)
        self.congestion_count_thresh = int(congestion_count_thresh)

        self._states: Dict[int, Dict[str, Any]] = {}
        self.seen_vehicle_ids = set()

    def reset(self):
        self.tracker = PersonTracker(max_age=25, iou_thresh=0.25, high_thresh=0.40, low_thresh=0.10)
        self._states.clear()
        self.seen_vehicle_ids.clear()

    @staticmethod
    def _iou(a: List[int], b: List[int]) -> float:
        x1, y1 = max(a[0], b[0]), max(a[1], b[1])
        x2, y2 = min(a[2], b[2]), min(a[3], b[3])
        inter = max(0, x2 - x1) * max(0, y2 - y1)
        if inter == 0:
            return 0.0
        area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
        area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
        return inter / float(area_a + area_b - inter)

    @staticmethod
    def _match_label(track_bbox: List[int], vehicle_detections: List[Dict[str, Any]]) -> str:
        best_label = "vehicle"
        best_iou = 0.0
        for det in vehicle_detections:
            score = VehicleAnalyzer._iou(track_bbox, det.get("bbox", [0, 0, 0, 0]))
            if score > best_iou:
                best_iou = score
                best_label = det.get("label", "vehicle")
        return best_label

    def update(
        self,
        vehicle_detections: List[Dict[str, Any]],
        frame_size: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        now = time.time()
        h = frame_size[1] if frame_size and frame_size[1] > 0 else 480
        scale = max(0.5, h / 480.0)

        tracks = self.tracker.update(vehicle_detections)
        active_ids = {t["track_id"] for t in tracks}
        events: List[Dict[str, Any]] = []
        enriched_tracks: List[Dict[str, Any]] = []

        # Prune old states
        for tid in list(self._states.keys()):
            if tid not in active_ids and (now - self._states[tid]["last_time"]) > 5.0:
                del self._states[tid]

        class_counts: Dict[str, int] = {}
        wrong_way_count = 0
        stopped_count = 0

        for t in tracks:
            tid = t["track_id"]
            self.seen_vehicle_ids.add(tid)
            cx, cy = float(t["center"][0]), float(t["center"][1])
            label = self._match_label(t["bbox"], vehicle_detections)
            class_counts[label] = class_counts.get(label, 0) + 1

            st = self._states.get(tid)
            if st is None:
                st = {
                    "pos": (cx, cy),
                    "last_time": now,
                    "speed": 0.0,
                    "accel": 0.0,
                    "stationary_since": now,
                    "label": label,
                    "direction": (0.0, 0.0),
                }
                self._states[tid] = st
            else:
                dt = max(0.05, now - st["last_time"])
                dx, dy = cx - st["pos"][0], cy - st["pos"][1]
                speed = math.hypot(dx, dy) / dt
                accel = (speed - st["speed"]) / dt
                prev_speed = st["speed"]

                # Sudden braking / stopping indicators
                if prev_speed > 90.0 * scale and accel < -140.0 * scale:
                    events.append({
                        "type": "sudden_braking",
                        "trackId": f"VEH-{tid}",
                        "vehicleClass": label,
                        "speedPxPerSec": round(speed, 1),
                        "decelPxPerSec2": round(accel, 1),
                        "confidence": 0.72,
                        "requiresVerification": True,
                    })
                    if speed < 15.0 * scale:
                        events.append({
                            "type": "sudden_stop",
                            "trackId": f"VEH-{tid}",
                            "vehicleClass": label,
                            "confidence": 0.75,
                            "requiresVerification": True,
                        })

                if speed < 12.0 * scale:
                    if st["stationary_since"] is None:
                        st["stationary_since"] = now
                else:
                    st["stationary_since"] = None

                st["pos"] = (cx, cy)
                st["last_time"] = now
                st["speed"] = speed
                st["accel"] = accel
                st["label"] = label
                st["direction"] = (dx / dt, dy / dt)

            dwell = round(now - st["stationary_since"], 1) if st["stationary_since"] is not None else 0.0
            is_stationary = dwell >= self.stationary_seconds_thresh
            if st["speed"] < 12.0 * scale:
                stopped_count += 1
            if is_stationary:
                events.append({
                    "type": "stationary_or_parking_indicator",
                    "trackId": f"VEH-{tid}",
                    "vehicleClass": label,
                    "dwellSeconds": dwell,
                    "confidence": 0.70,
                    "requiresVerification": True,
                })

            is_wrong_way = False
            if self.expected_direction and st["speed"] > 30.0 * scale:
                ex, ey = self.expected_direction
                vx, vy = st["direction"]
                emag = math.hypot(ex, ey)
                vmag = math.hypot(vx, vy)
                if emag > 1e-3 and vmag > 1e-3:
                    cos_sim = (vx * ex + vy * ey) / (vmag * emag)
                    if cos_sim < -0.5:
                        is_wrong_way = True
                        wrong_way_count += 1
                        events.append({
                            "type": "wrong_way_indicator",
                            "trackId": f"VEH-{tid}",
                            "vehicleClass": label,
                            "speedPxPerSec": round(st["speed"], 1),
                            "confidence": 0.78,
                            "requiresVerification": True,
                        })

            enriched_tracks.append({
                "track_id": tid,
                "label": label,
                "bbox": t["bbox"],
                "confidence": t["confidence"],
                "speedPxPerSec": round(st["speed"], 1),
                "accelPxPerSec2": round(st["accel"], 1),
                "stationarySeconds": dwell,
                "wrongWay": is_wrong_way,
            })

        # Potential vehicle collision indicator (overlap + low/dropping speed)
        for i in range(len(enriched_tracks)):
            for j in range(i + 1, len(enriched_tracks)):
                a, b = enriched_tracks[i], enriched_tracks[j]
                overlap = self._iou(a["bbox"], b["bbox"])
                if overlap >= 0.25 and (a["accelPxPerSec2"] < -80.0 * scale or b["accelPxPerSec2"] < -80.0 * scale):
                    events.append({
                        "type": "possible_collision_indicator",
                        "trackIds": [f"VEH-{a['track_id']}", f"VEH-{b['track_id']}"],
                        "iou": round(overlap, 2),
                        "confidence": 0.65,
                        "requiresVerification": True,
                    })

        count = len(enriched_tracks)
        if count >= self.congestion_count_thresh:
            congestion = "HIGH"
        elif count >= max(3, self.congestion_count_thresh // 2):
            congestion = "MODERATE"
        else:
            congestion = "LOW"

        return {
            "activeCount": count,
            "cumulativeCount": len(self.seen_vehicle_ids),
            "classCounts": class_counts,
            "stoppedCount": stopped_count,
            "wrongWayCount": wrong_way_count,
            "congestionLevel": congestion,
            "tracks": enriched_tracks,
            "events": events,
        }
