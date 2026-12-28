"""
Adaptive Baseline Anomaly Detection Engine.

Learns rolling per-camera normal activity statistics (EMA mean & variance) for:
- Person count
- Vehicle count
- Average crowd speed
- Motion / optical flow energy

Explicitly separates confirmed `OBSERVED_EVENT` vs statistical `UNCERTAIN_ANOMALY`
and flags low-light / nighttime activity indicators.
"""
import math
from typing import Any, Dict, List, Optional

import numpy as np


class _MetricBaseline:
    def __init__(self, alpha: float = 0.05):
        self.alpha = alpha
        self.mean = 0.0
        self.var = 1.0
        self.samples = 0

    def update_and_score(self, value: float) -> float:
        if self.samples == 0:
            self.mean = value
            self.var = 1.0
            self.samples = 1
            return 0.0
        std = math.sqrt(max(self.var, 0.25))
        z_score = abs(value - self.mean) / std
        # EMA update (slightly dampened on extreme spikes to avoid polluting baseline)
        rate = self.alpha * (0.2 if z_score > 3.5 else 1.0)
        diff = value - self.mean
        self.mean += rate * diff
        self.var = (1.0 - rate) * (self.var + rate * diff * diff)
        self.samples += 1
        return z_score


class AnomalyEngine:
    def __init__(self, warmup_samples: int = 25, z_threshold: float = 3.0, night_luma_thresh: float = 55.0):
        self.warmup_samples = int(warmup_samples)
        self.z_threshold = float(z_threshold)
        self.night_luma_thresh = float(night_luma_thresh)
        self._metrics: Dict[str, _MetricBaseline] = {
            "person_count": _MetricBaseline(),
            "vehicle_count": _MetricBaseline(),
            "crowd_speed": _MetricBaseline(),
            "motion_energy": _MetricBaseline(),
        }

    def reset(self):
        for k in self._metrics:
            self._metrics[k] = _MetricBaseline()

    def update(
        self,
        person_count: int,
        vehicle_count: int = 0,
        crowd_speed: float = 0.0,
        motion_energy: float = 0.0,
        frame: Optional[np.ndarray] = None,
        observed_events: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        values = {
            "person_count": float(person_count),
            "vehicle_count": float(vehicle_count),
            "crowd_speed": float(crowd_speed),
            "motion_energy": float(motion_energy),
        }

        z_scores: Dict[str, float] = {}
        anomalies: List[Dict[str, Any]] = []

        for name, val in values.items():
            baseline = self._metrics[name]
            z = baseline.update_and_score(val)
            z_scores[name] = round(z, 2)
            if baseline.samples >= self.warmup_samples and z >= self.z_threshold:
                anomalies.append({
                    "kind": "UNCERTAIN_ANOMALY",
                    "metric": name,
                    "value": round(val, 2),
                    "baselineMean": round(baseline.mean, 2),
                    "zScore": round(z, 2),
                    "confidence": round(min(0.95, 0.5 + (z - self.z_threshold) * 0.12), 2),
                    "description": (
                        f"Statistical deviation on {name} (value={val:.1f}, baseline={baseline.mean:.1f}, z={z:.1f})."
                    ),
                    "requiresVerification": True,
                })

        # Low-light / nighttime luminance indicator
        mean_luma = None
        night_activity = False
        if frame is not None and hasattr(frame, "size") and frame.size > 0:
            mean_luma = round(float(np.mean(frame)), 1)
            if mean_luma < self.night_luma_thresh and person_count > 0:
                night_activity = True
                anomalies.append({
                    "kind": "OBSERVED_EVENT",
                    "metric": "low_light_activity",
                    "value": float(person_count),
                    "luminance": mean_luma,
                    "confidence": 0.72,
                    "description": (
                        f"Human presence ({person_count}) observed under low-light conditions (luma={mean_luma})."
                    ),
                    "requiresVerification": True,
                })

        sample_count = self._metrics["person_count"].samples
        return {
            "baselineReady": sample_count >= self.warmup_samples,
            "samplesObserved": sample_count,
            "warmupTarget": self.warmup_samples,
            "meanLuminance": mean_luma,
            "lowLightActivity": night_activity,
            "zScores": z_scores,
            "observedEvents": list(observed_events or []),
            "anomalies": anomalies,
            "anomalyCount": len(anomalies),
        }
