"""
Object Presence & Person-Object Interaction Analyzer.

Tracks portable items & bags (`backpack`, `handbag`, `suitcase`, `bottle`,
`laptop`, `cell phone`) and reports strictly observable events:
- Unattended baggage indicator (stationary + no nearby person)
- Unexpected object appearance / disappearance
- Person-object proximity (carrying / holding / pickup / drop indicators)

Never labels criminal intent or accuses anyone of theft.
"""
import math
import time
from typing import Any, Dict, List, Optional, Tuple


class ObjectInteractionAnalyzer:
    def __init__(
        self,
        unattended_seconds: float = 15.0,
        proximity_radius_px: float = 110.0,
        match_dist_px: float = 65.0,
        disappear_seconds: float = 3.0,
    ):
        self.unattended_seconds = float(unattended_seconds)
        self.proximity_radius_px = float(proximity_radius_px)
        self.match_dist_px = float(match_dist_px)
        self.disappear_seconds = float(disappear_seconds)
        self._objects: Dict[int, Dict[str, Any]] = {}
        self._next_id = 1

    def reset(self):
        self._objects.clear()
        self._next_id = 1

    @staticmethod
    def _center(bbox: List[int]) -> Tuple[float, float]:
        return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)

    def update(
        self,
        item_detections: List[Dict[str, Any]],
        person_tracks: List[Dict[str, Any]],
        frame_size: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        now = time.time()
        h = frame_size[1] if frame_size and frame_size[1] > 0 else 480
        scale = max(0.5, h / 480.0)
        prox_thresh = self.proximity_radius_px * scale
        match_thresh = self.match_dist_px * scale

        events: List[Dict[str, Any]] = []
        matched_obj_ids = set()

        for det in item_detections:
            bbox = det.get("bbox", [0, 0, 0, 0])
            label = det.get("label", "object")
            category = det.get("category", "item")
            cx, cy = self._center(bbox)

            # Match existing tracked object by label + nearest center
            best_id = None
            best_dist = float("inf")
            for oid, obj in self._objects.items():
                if oid in matched_obj_ids or obj["label"] != label:
                    continue
                d = math.hypot(cx - obj["center"][0], cy - obj["center"][1])
                if d < match_thresh and d < best_dist:
                    best_dist = d
                    best_id = oid

            # Find nearest person
            nearest_person = None
            nearest_p_dist = float("inf")
            for pt in person_tracks:
                px, py = float(pt["center"][0]), float(pt["center"][1])
                d = math.hypot(cx - px, cy - py)
                if d < nearest_p_dist:
                    nearest_p_dist = d
                    nearest_person = pt["track_id"]
            is_attended = nearest_p_dist <= prox_thresh

            if best_id is None:
                oid = self._next_id
                self._next_id += 1
                self._objects[oid] = {
                    "id": oid,
                    "label": label,
                    "category": category,
                    "bbox": bbox,
                    "center": (cx, cy),
                    "first_seen": now,
                    "last_seen": now,
                    "unattended_since": None if is_attended else now,
                    "was_attended": is_attended,
                    "last_person_id": nearest_person if is_attended else None,
                    "alerted_unattended": False,
                }
                matched_obj_ids.add(oid)
                events.append({
                    "type": "object_appeared",
                    "objectId": f"OBJ-{oid}",
                    "label": label,
                    "category": category,
                    "confidence": float(det.get("confidence", 0.5)),
                })
            else:
                obj = self._objects[best_id]
                matched_obj_ids.add(best_id)
                prev_attended = obj["was_attended"]
                obj["bbox"] = bbox
                obj["center"] = (cx, cy)
                obj["last_seen"] = now

                if is_attended:
                    if not prev_attended:
                        events.append({
                            "type": "person_object_interaction",
                            "objectId": f"OBJ-{best_id}",
                            "label": label,
                            "personId": f"TRK-{nearest_person}",
                            "indicator": "approached_or_picked_up",
                            "confidence": 0.68,
                            "requiresVerification": True,
                        })
                    obj["unattended_since"] = None
                    obj["was_attended"] = True
                    obj["last_person_id"] = nearest_person
                    obj["alerted_unattended"] = False
                else:
                    if prev_attended:
                        events.append({
                            "type": "object_placed_or_left",
                            "objectId": f"OBJ-{best_id}",
                            "label": label,
                            "lastPersonId": f"TRK-{obj['last_person_id']}" if obj["last_person_id"] else None,
                            "confidence": 0.66,
                            "requiresVerification": True,
                        })
                    if obj["unattended_since"] is None:
                        obj["unattended_since"] = now
                    obj["was_attended"] = False

                    dwell = now - obj["unattended_since"]
                    if category == "bag" and dwell >= self.unattended_seconds and not obj["alerted_unattended"]:
                        obj["alerted_unattended"] = True
                        events.append({
                            "type": "unattended_baggage",
                            "objectId": f"OBJ-{best_id}",
                            "label": label,
                            "unattendedSeconds": round(dwell, 1),
                            "confidence": 0.78,
                            "requiresVerification": True,
                        })

        # Check disappeared objects
        for oid in list(self._objects.keys()):
            if oid not in matched_obj_ids:
                obj = self._objects[oid]
                if (now - obj["last_seen"]) >= self.disappear_seconds:
                    events.append({
                        "type": "object_disappeared",
                        "objectId": f"OBJ-{oid}",
                        "label": obj["label"],
                        "lastPersonId": f"TRK-{obj['last_person_id']}" if obj["last_person_id"] else None,
                        "confidence": 0.60,
                        "requiresVerification": True,
                    })
                    del self._objects[oid]

        active_items = []
        unattended_count = 0
        for obj in self._objects.values():
            unatt_s = round(now - obj["unattended_since"], 1) if obj["unattended_since"] is not None else 0.0
            is_unatt = obj["category"] == "bag" and unatt_s >= self.unattended_seconds
            if is_unatt:
                unattended_count += 1
            active_items.append({
                "objectId": f"OBJ-{obj['id']}",
                "label": obj["label"],
                "category": obj["category"],
                "bbox": obj["bbox"],
                "attended": obj["was_attended"],
                "unattendedSeconds": unatt_s,
                "unattendedFlag": is_unatt,
                "lastPersonId": f"TRK-{obj['last_person_id']}" if obj["last_person_id"] else None,
            })

        return {
            "trackedObjectCount": len(active_items),
            "unattendedCount": unattended_count,
            "objects": active_items,
            "events": events,
        }
