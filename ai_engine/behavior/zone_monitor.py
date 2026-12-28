import time
import logging
from typing import List, Dict, Any, Tuple, Optional

logger = logging.getLogger(__name__)


class VirtualTripwire:
    def __init__(
        self,
        wire_id: str,
        pt1: Tuple[float, float],
        pt2: Tuple[float, float],
        name: str = "Tripwire Alpha",
        normalized: bool = False,
    ):
        self.id = wire_id
        self.pt1 = pt1
        self.pt2 = pt2
        self.name = name
        self.normalized = normalized
        self.breached_tracks = set()

    def resolve_points(self, width: int, height: int) -> Tuple[Tuple[int, int], Tuple[int, int]]:
        if self.normalized:
            return (
                (int(round(self.pt1[0] * width)), int(round(self.pt1[1] * height))),
                (int(round(self.pt2[0] * width)), int(round(self.pt2[1] * height))),
            )
        return (int(self.pt1[0]), int(self.pt1[1])), (int(self.pt2[0]), int(self.pt2[1]))

    def intersects(
        self,
        p1: Tuple[int, int],
        p2: Tuple[int, int],
        frame_size: Optional[Tuple[int, int]] = None,
    ) -> bool:
        """Determines if segment (p1, p2) intersects with tripwire (pt1, pt2)."""
        def ccw(A, B, C):
            return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

        w, h = frame_size if frame_size else (640, 480)
        A, B = self.resolve_points(w, h)
        C, D = p1, p2
        return ccw(A, C, D) != ccw(B, C, D) and ccw(A, B, C) != ccw(A, B, D)


class RestrictedZone:
    def __init__(
        self,
        zone_id: str,
        polygon: List[Tuple[float, float]],
        name: str = "Restricted Bay",
        normalized: bool = False,
    ):
        self.id = zone_id
        self.polygon = polygon
        self.name = name
        self.normalized = normalized
        self.active_violators = set()

    def resolve_polygon(self, width: int, height: int) -> List[Tuple[int, int]]:
        if self.normalized:
            return [(int(round(x * width)), int(round(y * height))) for x, y in self.polygon]
        return [(int(x), int(y)) for x, y in self.polygon]

    def contains_point(self, pt: Tuple[int, int], frame_size: Optional[Tuple[int, int]] = None) -> bool:
        """Ray-casting algorithm to test point-in-polygon."""
        w, h = frame_size if frame_size else (640, 480)
        poly = self.resolve_polygon(w, h)
        x, y = pt
        n = len(poly)
        if n < 3:
            return False
        inside = False
        p1x, p1y = poly[0]
        for i in range(n + 1):
            p2x, p2y = poly[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside


class ZoneMonitor:
    """
    Real-Time Perimeter & Tripwire Intrusion Analyzer.
    Uses resolution-independent normalized coordinates (0.0-1.0) so boundaries
    work accurately on 640x360, 640x480, 1280x720, 1920x1080, or any aspect ratio.
    """
    def __init__(self, frame_size: Optional[Tuple[int, int]] = None):
        self.default_frame_size = frame_size or (640, 480)
        self.zones: Dict[str, RestrictedZone] = {
            "ZONE-HIGH-SEC": RestrictedZone(
                "ZONE-HIGH-SEC",
                [(0.69, 0.54), (0.98, 0.54), (0.98, 0.96), (0.69, 0.96)],
                name="High Security Perimeter",
                normalized=True,
            )
        }
        self.tripwires: Dict[str, VirtualTripwire] = {
            "TW-01": VirtualTripwire(
                "TW-01",
                (0.08, 0.85),
                (0.92, 0.85),
                name="Perimeter Virtual Tripwire #1",
                normalized=True,
            )
        }
        self.prev_positions: Dict[int, Tuple[int, int]] = {}
        self.prev_centers: Dict[int, Tuple[int, int]] = {}
        self.zone_entry_times: Dict[Tuple[str, int], float] = {}
        self.cooldowns: Dict[str, float] = {}  # alert_key -> timestamp
        self.on_breach_alert = None  # Callback (dict) -> None

    def add_zone(
        self,
        zone_id: str,
        polygon: List[Tuple[float, float]],
        name: str = "Restricted Zone",
        normalized: bool = True,
    ) -> RestrictedZone:
        zone = RestrictedZone(zone_id, polygon, name=name, normalized=normalized)
        self.zones[zone_id] = zone
        return zone

    def remove_zone(self, zone_id: str) -> bool:
        return self.zones.pop(zone_id, None) is not None

    def add_tripwire(
        self,
        wire_id: str,
        pt1: Tuple[float, float],
        pt2: Tuple[float, float],
        name: str = "Virtual Tripwire",
        normalized: bool = True,
    ) -> VirtualTripwire:
        wire = VirtualTripwire(wire_id, pt1, pt2, name=name, normalized=normalized)
        self.tripwires[wire_id] = wire
        return wire

    def remove_tripwire(self, wire_id: str) -> bool:
        return self.tripwires.pop(wire_id, None) is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "zones": [
                {
                    "id": z.id,
                    "name": z.name,
                    "polygon": z.polygon,
                    "normalized": z.normalized,
                    "activeViolators": sorted(z.active_violators),
                }
                for z in self.zones.values()
            ],
            "tripwires": [
                {
                    "id": tw.id,
                    "name": tw.name,
                    "pt1": tw.pt1,
                    "pt2": tw.pt2,
                    "normalized": tw.normalized,
                }
                for tw in self.tripwires.values()
            ],
        }

    @staticmethod
    def _track_anchor(track: Dict[str, Any]) -> Tuple[int, int]:
        """Uses bottom-center foot point when bbox is available for accurate ground-plane zone entry."""
        bbox = track.get("bbox")
        if bbox and len(bbox) == 4:
            return (int((bbox[0] + bbox[2]) / 2), int(bbox[3]))
        cx, cy = track["center"]
        return (int(cx), int(cy))

    def update(
        self,
        tracks: List[Dict[str, Any]],
        camera_id: str = "CAM-02",
        frame_size: Optional[Tuple[int, int]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Analyzes active tracks against tripwires and restricted zones.
        Returns list of breach events detected this frame.
        """
        now = time.time()
        effective_size = frame_size or self.default_frame_size
        breaches = []

        for track in tracks:
            tid = track["track_id"]
            cx, cy = self._track_anchor(track)
            ccx, ccy = int(track["center"][0]), int(track["center"][1])
            prev_pos = self.prev_positions.get(tid, (cx, cy))
            prev_center = self.prev_centers.get(tid, (ccx, ccy))

            # 1. Test Restricted Zone containment
            for zid, zone in self.zones.items():
                is_inside = zone.contains_point((cx, cy), frame_size=effective_size)
                entry_key = (zid, tid)
                if is_inside:
                    zone.active_violators.add(tid)
                    entered_at = self.zone_entry_times.setdefault(entry_key, now)
                    zone_dwell = round(now - entered_at, 1)
                    cooldown_key = f"{camera_id}_{zid}_{tid}"
                    if now - self.cooldowns.get(cooldown_key, 0) > 15.0:
                        self.cooldowns[cooldown_key] = now
                        event = {
                            "type": "ZONE_BREACH",
                            "camera_id": camera_id,
                            "zone_id": zid,
                            "zone_name": zone.name,
                            "track_id": tid,
                            "position": (cx, cy),
                            "dwell_time": zone_dwell,
                            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        }
                        breaches.append(event)
                        if callable(self.on_breach_alert):
                            self.on_breach_alert(event)
                else:
                    zone.active_violators.discard(tid)
                    self.zone_entry_times.pop(entry_key, None)

            # 2. Test Virtual Tripwire crossing (foot-point OR center trajectory)
            if tid in self.prev_positions and (prev_pos != (cx, cy) or prev_center != (ccx, ccy)):
                for tw_id, wire in self.tripwires.items():
                    crossed = (
                        wire.intersects(prev_pos, (cx, cy), frame_size=effective_size)
                        or wire.intersects(prev_center, (ccx, ccy), frame_size=effective_size)
                    )
                    if crossed:
                        cooldown_key = f"{camera_id}_{tw_id}_{tid}"
                        if now - self.cooldowns.get(cooldown_key, 0) > 15.0:
                            self.cooldowns[cooldown_key] = now
                            event = {
                                "type": "TRIPWIRE_BREACH",
                                "camera_id": camera_id,
                                "tripwire_id": tw_id,
                                "tripwire_name": wire.name,
                                "track_id": tid,
                                "position": (cx, cy),
                                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            }
                            breaches.append(event)
                            if callable(self.on_breach_alert):
                                self.on_breach_alert(event)

            self.prev_positions[tid] = (cx, cy)
            self.prev_centers[tid] = (ccx, ccy)

        # Cleanup departed tracks (including stale zone violator sets and entry timers)
        active_tids = {t["track_id"] for t in tracks}
        for tid in list(self.prev_positions.keys()):
            if tid not in active_tids:
                del self.prev_positions[tid]
                self.prev_centers.pop(tid, None)
        for zone in self.zones.values():
            zone.active_violators.intersection_update(active_tids)
        for entry_key in list(self.zone_entry_times.keys()):
            if entry_key[1] not in active_tids:
                del self.zone_entry_times[entry_key]

        return breaches

    def annotate_frame(self, frame) -> Any:
        """Renders cyber HUD virtual tripwires and restricted zones scaled to frame size."""
        try:
            import cv2
            import numpy as np
        except ImportError:
            return frame

        if frame is None or not hasattr(frame, "shape"):
            return frame

        h, w = frame.shape[:2]
        overlay = frame.copy()

        # Render Restricted Zones
        for zone in self.zones.values():
            poly = zone.resolve_polygon(w, h)
            pts = np.array(poly, np.int32).reshape((-1, 1, 2))
            is_breached = len(zone.active_violators) > 0

            fill_color = (0, 0, 180) if is_breached else (80, 20, 120)
            border_color = (0, 0, 255) if is_breached else (200, 100, 255)

            cv2.fillPoly(overlay, [pts], fill_color)
            cv2.polylines(frame, [pts], True, border_color, 2, cv2.LINE_AA)

            lx, ly = poly[0]
            label = f"[RESTRICTED] {zone.name}" + (" - BREACH DETECTED!" if is_breached else "")
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.38, 1)
            lx_clamped = min(max(4, lx), max(4, w - tw - 10))
            ly_clamped = max(18, ly)
            cv2.rectangle(frame, (lx_clamped, ly_clamped - 15), (lx_clamped + tw + 6, ly_clamped), (0, 0, 0), -1)
            cv2.putText(
                frame,
                label,
                (lx_clamped + 3, ly_clamped - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.38,
                (0, 50, 255) if is_breached else (220, 150, 255),
                1,
                cv2.LINE_AA,
            )

        cv2.addWeighted(overlay, 0.25, frame, 0.75, 0, frame)

        # Render Virtual Tripwires
        for wire in self.tripwires.values():
            p1, p2 = wire.resolve_points(w, h)
            cv2.line(frame, p1, p2, (0, 230, 255), 2, cv2.LINE_AA)
            mx = (p1[0] + p2[0]) // 2
            my = (p1[1] + p2[1]) // 2
            cv2.putText(
                frame,
                f"-- {wire.name} --",
                (max(6, mx - 90), max(14, my - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.36,
                (0, 230, 255),
                1,
                cv2.LINE_AA,
            )

        return frame
