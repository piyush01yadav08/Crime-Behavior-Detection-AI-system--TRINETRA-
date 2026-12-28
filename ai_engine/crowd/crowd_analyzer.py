"""
Crowd Behaviour, Flow & Density Analyzer.

Uses tracked person positions + velocities and optional downscaled Farneback
optical flow (CPU-friendly 160x90) to report observable crowd indicators:
- People count & normalized density
- Average crowd speed & dominant flow vector
- Gathering / dispersal indicators
- Opposite-direction flow indicator
- Simple linear queue detection & bottleneck/congestion status
- Stampede-risk indicator (clearly marked requires_verification=True)
"""
import math
import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


class CrowdAnalyzer:
    def __init__(self, history_size: int = 20, congestion_threshold: int = 8):
        self.congestion_threshold = int(congestion_threshold)
        self._prev_centers: Dict[int, Tuple[float, float]] = {}
        self._prev_time: Optional[float] = None
        self._count_history = deque(maxlen=history_size)
        self._prev_gray_small: Optional[np.ndarray] = None

    def reset(self):
        self._prev_centers.clear()
        self._prev_time = None
        self._count_history.clear()
        self._prev_gray_small = None

    def _compute_optical_flow(self, frame) -> Tuple[float, Optional[Tuple[float, float]]]:
        """Fast downscaled Farneback optical flow summary."""
        if frame is None:
            return 0.0, None
        try:
            import cv2
            small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
            if self._prev_gray_small is None or self._prev_gray_small.shape != gray.shape:
                self._prev_gray_small = gray
                return 0.0, None
            flow = cv2.calcOpticalFlowFarneback(
                self._prev_gray_small, gray, None, 0.5, 2, 11, 2, 5, 1.1, 0
            )
            self._prev_gray_small = gray
            mag = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
            mean_mag = float(np.mean(mag))
            fx = float(np.mean(flow[..., 0]))
            fy = float(np.mean(flow[..., 1]))
            return round(mean_mag, 3), (round(fx, 3), round(fy, 3))
        except Exception:
            return 0.0, None

    @staticmethod
    def _estimate_queue_length(centers: List[Tuple[float, float]], scale: float) -> int:
        """Detects collinear groups of >= 3 stationary/slow subjects spaced within queue range."""
        if len(centers) < 3:
            return 0
        # Sort along dominant axis (x or y spread)
        xs = [c[0] for c in centers]
        ys = [c[1] for c in centers]
        horizontal = (max(xs) - min(xs)) >= (max(ys) - min(ys))
        ordered = sorted(centers, key=lambda p: p[0] if horizontal else p[1])
        max_step = 95.0 * scale
        max_perp = 45.0 * scale

        best_run = 1
        cur_run = 1
        for i in range(1, len(ordered)):
            dx = abs(ordered[i][0] - ordered[i - 1][0])
            dy = abs(ordered[i][1] - ordered[i - 1][1])
            along, perp = (dx, dy) if horizontal else (dy, dx)
            if along <= max_step and perp <= max_perp:
                cur_run += 1
                best_run = max(best_run, cur_run)
            else:
                cur_run = 1
        return best_run if best_run >= 3 else 0

    def update(
        self,
        tracks: List[Dict[str, Any]],
        frame=None,
        frame_size: Optional[Tuple[int, int]] = None,
        enable_optical_flow: bool = True,
    ) -> Dict[str, Any]:
        now = time.time()
        dt = max(0.05, now - self._prev_time) if self._prev_time is not None else 0.1
        self._prev_time = now

        w, h = frame_size if frame_size else (
            (frame.shape[1], frame.shape[0]) if frame is not None and hasattr(frame, "shape") else (640, 480)
        )
        scale = max(0.5, h / 480.0)
        area_norm = max(1.0, (w * h) / (640.0 * 480.0))

        count = len(tracks)
        self._count_history.append(count)
        centers = [tuple(map(float, t["center"])) for t in tracks]

        velocities: List[Tuple[float, float]] = []
        speeds: List[float] = []
        new_centers: Dict[int, Tuple[float, float]] = {}

        for t in tracks:
            tid = t["track_id"]
            c = (float(t["center"][0]), float(t["center"][1]))
            new_centers[tid] = c
            if tid in self._prev_centers:
                px, py = self._prev_centers[tid]
                vx, vy = (c[0] - px) / dt, (c[1] - py) / dt
                velocities.append((vx, vy))
                speeds.append(math.hypot(vx, vy))
        self._prev_centers = new_centers

        avg_speed = round(sum(speeds) / len(speeds), 1) if speeds else 0.0
        max_speed = round(max(speeds), 1) if speeds else 0.0

        # Dominant flow direction (degrees, 0 = right, 90 = down)
        flow_vec = None
        flow_angle_deg = None
        opposite_flow = False
        moving = [v for v in velocities if math.hypot(*v) > 25.0 * scale]
        if moving:
            mx = sum(v[0] for v in moving) / len(moving)
            my = sum(v[1] for v in moving) / len(moving)
            flow_vec = (round(mx, 1), round(my, 1))
            if math.hypot(mx, my) > 10.0 * scale:
                flow_angle_deg = round(math.degrees(math.atan2(my, mx)), 1)
                # Detect opposite-direction movement against mean flow
                opposing = 0
                mmag = math.hypot(mx, my)
                for vx, vy in moving:
                    vmag = math.hypot(vx, vy)
                    cos_sim = (vx * mx + vy * my) / (vmag * mmag)
                    if cos_sim < -0.5:
                        opposing += 1
                opposite_flow = opposing >= 1 and len(moving) >= 3

        # Spread / gathering / dispersal
        spread_px = 0.0
        if len(centers) >= 2:
            cx_m = sum(c[0] for c in centers) / len(centers)
            cy_m = sum(c[1] for c in centers) / len(centers)
            spread_px = round(
                sum(math.hypot(c[0] - cx_m, c[1] - cy_m) for c in centers) / len(centers), 1
            )

        density_score = round(count / area_norm, 2)
        if count >= self.congestion_threshold:
            density_level = "CRITICAL"
        elif count >= max(4, self.congestion_threshold // 2):
            density_level = "HIGH"
        elif count >= 2:
            density_level = "MODERATE"
        else:
            density_level = "LOW"

        # Trend: gathering vs dispersal
        gathering = False
        dispersing = False
        if len(self._count_history) >= 5:
            prev_avg = sum(list(self._count_history)[:3]) / 3.0
            if count >= 3 and count - prev_avg >= 2.0:
                gathering = True
            elif prev_avg >= 3.0 and prev_avg - count >= 2.0:
                dispersing = True

        # Pairwise crowd dispersion check for rapid scatter
        sprinting = sum(1 for s in speeds if s > 155.0 * scale)
        stampede_risk = bool(count >= 4 and sprinting >= 3 and avg_speed > 130.0 * scale)
        queue_length = self._estimate_queue_length(centers, scale)
        bottleneck = bool(count >= 5 and avg_speed < 25.0 * scale and spread_px < 110.0 * scale)

        flow_energy, optical_vec = self._compute_optical_flow(frame) if enable_optical_flow else (0.0, None)

        indicators: List[str] = []
        if gathering:
            indicators.append("Crowd gathering")
        if dispersing:
            indicators.append("Crowd dispersal")
        if opposite_flow:
            indicators.append("Opposite-direction movement")
        if queue_length >= 3:
            indicators.append(f"Queue detected ({queue_length})")
        if bottleneck:
            indicators.append("Congestion / bottleneck indicator")
        if stampede_risk:
            indicators.append("Stampede-risk indicator (requires verification)")

        return {
            "count": count,
            "densityScore": density_score,
            "densityLevel": density_level,
            "avgSpeedPxPerSec": avg_speed,
            "maxSpeedPxPerSec": max_speed,
            "flowVector": flow_vec,
            "flowAngleDeg": flow_angle_deg,
            "spreadPx": spread_px,
            "queueLength": queue_length,
            "gathering": gathering,
            "dispersing": dispersing,
            "oppositeDirectionFlow": opposite_flow,
            "congestion": density_level == "CRITICAL" or bottleneck,
            "bottleneck": bottleneck,
            "stampedeRiskIndicator": stampede_risk,
            "opticalFlowEnergy": flow_energy,
            "opticalFlowVector": optical_vec,
            "indicators": indicators,
            "requiresVerification": bool(stampede_risk or bottleneck),
        }
