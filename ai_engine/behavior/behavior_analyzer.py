import math
import time
import logging
from collections import deque
from typing import List, Dict, Any, Tuple, Optional

from ..utils.constants import (
    BEHAVIOR_AGGRESSION,
    BEHAVIOR_CROWD_PANIC,
    BEHAVIOR_FALL,
    BEHAVIOR_FIGHT,
    BEHAVIOR_PURSUIT,
    BEHAVIOR_RUNNING,
)

logger = logging.getLogger(__name__)


class TrackKinematics:
    def __init__(self, track_id: int, pos: Tuple[int, int], bbox: List[int], current_time: float):
        self.track_id = track_id
        self.pos = pos
        self.prev_pos = pos
        self.bbox = bbox
        self.last_time = current_time
        self.updates = 1
        self.velocity = (0.0, 0.0)      # (vx, vy) px/s
        self.prev_velocity = (0.0, 0.0)
        self.speed = 0.0                # px/s
        self.direction_changes = 0
        self.aspect_ratios = deque([self._calc_ar(bbox)], maxlen=20)
        self.positions = deque([pos], maxlen=25)
        # Fall state
        self.fall_start_time: Optional[float] = None
        self.is_fallen = False
        self.fall_alerted = False
        # Running state
        self.run_start_time: Optional[float] = None
        self.is_running = False
        self.run_alerted = False
        # Fight state flag for frame annotation
        self.is_fighting = False

    def _calc_ar(self, bbox: List[int]) -> float:
        w = max(1, bbox[2] - bbox[0])
        h = max(1, bbox[3] - bbox[1])
        return round(h / w, 2)

    @property
    def box_height(self) -> float:
        return float(max(1, self.bbox[3] - self.bbox[1]))

    def smoothed_ar(self) -> float:
        recent = list(self.aspect_ratios)[-5:]
        recent.sort()
        return recent[len(recent) // 2]

    def update(
        self,
        pos: Tuple[int, int],
        bbox: List[int],
        current_time: float,
        run_speed_thresh: float = 135.0,
        run_duration_thresh: float = 0.35,
    ):
        dt = max(0.01, current_time - self.last_time)
        dx = pos[0] - self.pos[0]
        dy = pos[1] - self.pos[1]

        new_vel = (dx / dt, dy / dt)
        new_speed = math.sqrt(new_vel[0] ** 2 + new_vel[1] ** 2)

        # Count sharp direction reversals (characteristic of grappling/fighting)
        pm = math.hypot(self.velocity[0], self.velocity[1])
        nm = new_speed
        if pm > 25.0 and nm > 25.0:
            dot = (self.velocity[0] * new_vel[0] + self.velocity[1] * new_vel[1]) / (pm * nm)
            if dot < -0.25:
                self.direction_changes = min(10, self.direction_changes + 1)
            else:
                self.direction_changes = max(0, self.direction_changes - 0.1)

        self.prev_pos = self.pos
        self.prev_velocity = self.velocity
        self.velocity = new_vel
        self.speed = new_speed
        self.pos = pos
        self.bbox = bbox
        self.last_time = current_time
        self.updates += 1
        self.positions.append(pos)

        self.aspect_ratios.append(self._calc_ar(bbox))
        ar = self.aspect_ratios[-1]
        median_ar = self.smoothed_ar()

        # Fall analysis: start timer on horizontal posture, confirm after >=1.5s
        # only if median-smoothed aspect ratio stays collapsed and subject is motionless.
        if ar < 0.65:
            if self.fall_start_time is None:
                self.fall_start_time = current_time
            elif (current_time - self.fall_start_time) >= 1.5 and median_ar < 0.65 and self.speed < 60.0:
                self.is_fallen = True
        else:
            self.fall_start_time = None
            self.is_fallen = False
            self.fall_alerted = False

        # Running analysis: confirm sustained high speed (>= run_duration_thresh) to avoid single-frame jitter
        if self.speed >= run_speed_thresh and not self.is_fallen:
            if self.run_start_time is None:
                self.run_start_time = current_time
            elif (current_time - self.run_start_time) >= run_duration_thresh:
                self.is_running = True
        else:
            self.run_start_time = None
            self.is_running = False
            self.run_alerted = False


class BehaviorAnalyzer:
    """
    Multi-Modal Kinetic Behavior Analyzer:
    - Single-Subject Running / Sprinting Detection
    - Fight / Physical Altercation Detection (sustained close contact/overlap + agitation)
    - Aggressive Interaction & Rapid Closing Convergence
    - Slip, Trip & Fall Detection (median-smoothed aspect ratio)
    - Target-Directed Pursuit / Chase Detection (velocity alignment + heading toward target)
    - Crowd Panic Dispersal (multi-subject simultaneous high-speed movement)
    """
    def __init__(
        self,
        run_duration_thresh: float = 0.35,
        fight_duration_thresh: float = 0.50,
    ):
        self.kinematics: Dict[int, TrackKinematics] = {}
        self.cooldowns: Dict[str, float] = {}  # alert_key -> timestamp
        self.fight_pair_since: Dict[Tuple[int, int], float] = {}
        self.active_fight_pairs: List[Tuple[int, int]] = []
        self.active_chase_pairs: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []
        self.run_duration_thresh = float(run_duration_thresh)
        self.fight_duration_thresh = float(fight_duration_thresh)
        self.on_behavior_alert = None  # Callback (dict) -> None

    @staticmethod
    def _cosine_similarity(v1: Tuple[float, float], v2: Tuple[float, float]) -> float:
        m1 = math.sqrt(v1[0] ** 2 + v1[1] ** 2)
        m2 = math.sqrt(v2[0] ** 2 + v2[1] ** 2)
        if m1 < 1e-3 or m2 < 1e-3:
            return 0.0
        return (v1[0] * v2[0] + v1[1] * v2[1]) / (m1 * m2)

    @staticmethod
    def _bbox_iou(box_a: List[int], box_b: List[int]) -> float:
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

    def _emit_event(self, event: Dict[str, Any], events: List[Dict[str, Any]]):
        events.append(event)
        if callable(self.on_behavior_alert):
            self.on_behavior_alert(event)

    def update(
        self,
        tracks: List[Dict[str, Any]],
        camera_id: str = "CAM-02",
        frame_size: Optional[Tuple[int, int]] = None,
    ) -> List[Dict[str, Any]]:
        now = time.time()
        active_ids = {t["track_id"] for t in tracks}
        events: List[Dict[str, Any]] = []

        # Scale factor relative to a 480px reference height so thresholds work across resolutions
        frame_h = frame_size[1] if frame_size and frame_size[1] > 0 else 480
        scale = max(0.5, float(frame_h) / 480.0)

        run_speed_thresh = 135.0 * scale
        close_dist_thresh = 65.0 * scale
        fight_dist_thresh = 72.0 * scale
        fight_agitation_thresh = 85.0 * scale
        agg_speed_thresh = 130.0 * scale
        pursuit_lead_thresh = 165.0 * scale
        pursuit_follow_thresh = 145.0 * scale
        panic_speed_thresh = 160.0 * scale

        # Remove dead tracks
        for tid in list(self.kinematics.keys()):
            if tid not in active_ids and (now - self.kinematics[tid].last_time) > 3.0:
                del self.kinematics[tid]

        # Reset per-frame visual flags
        for k in self.kinematics.values():
            k.is_fighting = False
        self.active_fight_pairs = []
        self.active_chase_pairs = []

        # Update kinematics
        for t in tracks:
            tid = t["track_id"]
            pos = t["center"]
            bbox = t["bbox"]

            if tid not in self.kinematics:
                self.kinematics[tid] = TrackKinematics(tid, pos, bbox, now)
            else:
                self.kinematics[tid].update(
                    pos,
                    bbox,
                    now,
                    run_speed_thresh=run_speed_thresh,
                    run_duration_thresh=self.run_duration_thresh,
                )

        # 1. Fall / Collapse Detection
        for tid, k in self.kinematics.items():
            if tid not in active_ids:
                continue
            if k.is_fallen and not k.fall_alerted:
                cooldown_key = f"{camera_id}_fall_{tid}"
                if now - self.cooldowns.get(cooldown_key, 0) > 20.0:
                    k.fall_alerted = True
                    self.cooldowns[cooldown_key] = now
                    self._emit_event({
                        "behavior": BEHAVIOR_FALL,
                        "severity": "HIGH",
                        "riskScore": 84,
                        "confidence": 0.86,
                        "camera": camera_id,
                        "personId": f"TRK-{tid}",
                        "description": (
                            f"Subject TRK-{tid} sustained horizontal posture "
                            f"(smoothed AR={k.smoothed_ar():.2f}) for >=1.5s while stationary."
                        ),
                        "recommendedAction": "Dispatch medical first responders and security marshal immediately.",
                        "tags": ["Medical Assist", "Fall Incident", "High Risk"],
                    }, events)

        # 2. Running / Sprinting Detection (individual subject)
        for tid, k in self.kinematics.items():
            if tid not in active_ids or k.updates < 2:
                continue
            if k.is_running and not k.run_alerted:
                elapsed_run = (now - k.run_start_time) if k.run_start_time is not None else 0.0
                if elapsed_run >= self.run_duration_thresh:
                    cooldown_key = f"{camera_id}_run_{tid}"
                    if now - self.cooldowns.get(cooldown_key, 0) > 15.0:
                        k.run_alerted = True
                        self.cooldowns[cooldown_key] = now
                        self._emit_event({
                            "behavior": BEHAVIOR_RUNNING,
                            "severity": "MEDIUM",
                            "riskScore": 62,
                            "confidence": 0.82,
                            "camera": camera_id,
                            "personId": f"TRK-{tid}",
                            "speed": round(k.speed, 1),
                            "description": (
                                f"Subject TRK-{tid} sustained running velocity "
                                f"({k.speed:.0f} px/s) for {elapsed_run:.1f}s."
                            ),
                            "recommendedAction": "Monitor trajectory across adjacent cameras for potential flight or emergency.",
                            "tags": ["Running", "High Velocity", "Behavioral Alert"],
                        }, events)

        # Active tracks for pairwise / crowd analysis
        track_list = [k for k in self.kinematics.values() if k.track_id in active_ids and k.updates >= 2]
        n = len(track_list)
        seen_fight_pairs = set()

        # 3. Fight / Physical Altercation Detection (sustained overlap/contact + agitation)
        for i in range(n):
            for j in range(i + 1, n):
                k1, k2 = track_list[i], track_list[j]
                pair = (min(k1.track_id, k2.track_id), max(k1.track_id, k2.track_id))
                dist = math.hypot(k1.pos[0] - k2.pos[0], k1.pos[1] - k2.pos[1])
                iou = self._bbox_iou(k1.bbox, k2.bbox)
                combined_speed = k1.speed + k2.speed
                has_agitation = (
                    combined_speed > fight_agitation_thresh
                    or k1.direction_changes >= 1
                    or k2.direction_changes >= 1
                )

                in_altercation = (iou >= 0.12 or dist <= fight_dist_thresh) and has_agitation
                if in_altercation:
                    seen_fight_pairs.add(pair)
                    start_t = self.fight_pair_since.setdefault(pair, now)
                    duration = now - start_t
                    if duration >= self.fight_duration_thresh:
                        k1.is_fighting = True
                        k2.is_fighting = True
                        self.active_fight_pairs.append(pair)
                        fight_key = f"{camera_id}_fight_{pair[0]}_{pair[1]}"
                        if now - self.cooldowns.get(fight_key, 0) > 20.0:
                            self.cooldowns[fight_key] = now
                            self._emit_event({
                                "behavior": BEHAVIOR_FIGHT,
                                "severity": "CRITICAL",
                                "riskScore": 93,
                                "confidence": 0.87,
                                "camera": camera_id,
                                "personId": f"TRK-{pair[0]} & TRK-{pair[1]}",
                                "description": (
                                    f"Sustained physical altercation ({duration:.1f}s, IoU={iou:.2f}, "
                                    f"dist={dist:.0f} px) between TRK-{pair[0]} and TRK-{pair[1]}."
                                ),
                                "recommendedAction": "Dispatch security response team immediately to break up altercation.",
                                "tags": ["Fight", "Physical Altercation", "Critical Incident"],
                            }, events)

        # Clean up ended fight pair timers
        for pair in list(self.fight_pair_since.keys()):
            if pair not in seen_fight_pairs:
                del self.fight_pair_since[pair]

        # 4. Aggressive Interaction / Hostile Closing Velocity
        for i in range(n):
            for j in range(i + 1, n):
                k1, k2 = track_list[i], track_list[j]
                dist = math.hypot(k1.pos[0] - k2.pos[0], k1.pos[1] - k2.pos[1])
                prev_dist = math.hypot(k1.prev_pos[0] - k2.prev_pos[0], k1.prev_pos[1] - k2.prev_pos[1])
                is_closing = dist < prev_dist

                if dist < close_dist_thresh and is_closing:
                    closing_speed = k1.speed + k2.speed
                    if closing_speed > agg_speed_thresh:
                        pair_key = f"{camera_id}_agg_{min(k1.track_id, k2.track_id)}_{max(k1.track_id, k2.track_id)}"
                        if now - self.cooldowns.get(pair_key, 0) > 15.0:
                            self.cooldowns[pair_key] = now
                            self._emit_event({
                                "behavior": BEHAVIOR_AGGRESSION,
                                "severity": "HIGH",
                                "riskScore": 88,
                                "confidence": 0.88,
                                "camera": camera_id,
                                "personId": f"TRK-{k1.track_id} & TRK-{k2.track_id}",
                                "description": (
                                    f"Rapid physical convergence (closing speed {closing_speed:.0f} px/s, "
                                    f"distance {dist:.0f} px) between TRK-{k1.track_id} and TRK-{k2.track_id}."
                                ),
                                "recommendedAction": "Alert local patrol unit. Dispatch campus security to de-escalate confrontation.",
                                "tags": ["Hostile Vector", "Confrontation", "Public Area"],
                            }, events)

        # 5. Target-Directed Pursuit / Chase Detection
        # Requires k2 (chaser) to both align with k1's (runner's) direction AND move toward k1
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                target, chaser = track_list[i], track_list[j]
                if target.speed > pursuit_lead_thresh and chaser.speed > pursuit_follow_thresh:
                    to_target = (target.pos[0] - chaser.pos[0], target.pos[1] - chaser.pos[1])
                    dist = math.hypot(to_target[0], to_target[1])
                    alignment = self._cosine_similarity(target.velocity, chaser.velocity)
                    heading_to_target = self._cosine_similarity(chaser.velocity, to_target)

                    if (30.0 * scale) < dist < (200.0 * scale) and alignment > 0.5 and heading_to_target > 0.45:
                        self.active_chase_pairs.append((chaser.pos, target.pos))
                        chase_key = f"{camera_id}_chase_{chaser.track_id}_{target.track_id}"
                        if now - self.cooldowns.get(chase_key, 0) > 18.0:
                            self.cooldowns[chase_key] = now
                            self._emit_event({
                                "behavior": BEHAVIOR_PURSUIT,
                                "severity": "HIGH",
                                "riskScore": 82,
                                "confidence": 0.85,
                                "camera": camera_id,
                                "personId": f"TRK-{chaser.track_id} -> TRK-{target.track_id}",
                                "description": (
                                    f"Subject TRK-{chaser.track_id} actively chasing TRK-{target.track_id} "
                                    f"(dist {dist:.0f} px, alignment {alignment:.2f}, heading {heading_to_target:.2f})."
                                ),
                                "recommendedAction": "Broadcast alert to adjacent corridor cameras and dispatch field officer.",
                                "tags": ["Pursuit", "High Velocity", "Active Chase"],
                            }, events)

        # 6. Crowd Panic / Rapid Dispersal (if >= 3 subjects sprinting simultaneously)
        if n >= 3:
            sprinting = [k for k in track_list if k.speed > panic_speed_thresh]
            if len(sprinting) >= 3:
                panic_key = f"{camera_id}_panic"
                if now - self.cooldowns.get(panic_key, 0) > 25.0:
                    self.cooldowns[panic_key] = now
                    self._emit_event({
                        "behavior": BEHAVIOR_CROWD_PANIC,
                        "severity": "CRITICAL",
                        "riskScore": 92,
                        "confidence": 0.90,
                        "camera": camera_id,
                        "personId": "MULTIPLE_SUBJECTS",
                        "description": (
                            f"Simultaneous rapid acceleration flagged across {len(sprinting)} subjects."
                        ),
                        "recommendedAction": "Initiate Tier 1 Emergency protocol. Check audio feed and alert central security command.",
                        "tags": ["Crowd Panic", "Mass Dispersal", "Critical Incident"],
                    }, events)

        return events

    def annotate_frame(self, frame, active_ids: Optional[set] = None) -> Any:
        """Annotates fallen, fighting, running persons, and active chase vectors."""
        try:
            import cv2
        except ImportError:
            return frame

        if frame is None:
            return frame

        # Draw active chase arrow vectors
        for chaser_pos, target_pos in self.active_chase_pairs:
            cv2.arrowedLine(
                frame,
                (int(chaser_pos[0]), int(chaser_pos[1])),
                (int(target_pos[0]), int(target_pos[1])),
                (0, 220, 255),
                2,
                cv2.LINE_AA,
                tipLength=0.25,
            )

        for tid, k in self.kinematics.items():
            if active_ids is not None and tid not in active_ids:
                continue
            x1, y1, x2, y2 = k.bbox
            if k.is_fighting:
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
                alert_text = "CRITICAL: FIGHT DETECTED"
                (tw, _), _ = cv2.getTextSize(alert_text, cv2.FONT_HERSHEY_SIMPLEX, 0.50, 2)
                cv2.rectangle(frame, (x1, max(15, y1 - 22)), (x1 + tw + 6, max(25, y1)), (0, 0, 200), -1)
                cv2.putText(frame, alert_text, (x1 + 3, max(22, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 2, cv2.LINE_AA)
            elif k.is_fallen:
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
                alert_text = "EMERGENCY: FALL DETECTED"
                (tw, _), _ = cv2.getTextSize(alert_text, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 2)
                cv2.rectangle(frame, (x1, max(15, y1 - 22)), (x1 + tw + 6, max(25, y1)), (0, 0, 220), -1)
                cv2.putText(frame, alert_text, (x1 + 3, max(22, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 2, cv2.LINE_AA)
            elif k.is_running:
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 140, 255), 2)
                alert_text = f"RUNNING ({k.speed:.0f} px/s)"
                (tw, _), _ = cv2.getTextSize(alert_text, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
                cv2.rectangle(frame, (x1, max(15, y1 - 20)), (x1 + tw + 6, max(22, y1)), (0, 110, 220), -1)
                cv2.putText(frame, alert_text, (x1 + 3, max(19, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.44, (255, 255, 255), 1, cv2.LINE_AA)

        return frame
