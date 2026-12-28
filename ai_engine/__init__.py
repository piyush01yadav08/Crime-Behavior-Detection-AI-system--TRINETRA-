"""
TRINETRA AI Surveillance Engine
Includes:
- YOLOv8 Human & Vehicle Detection
- Kalman Filter + Hungarian IoU Tracking (ByteTrack-style)
- Loitering Dwell-Time Detection
- Kinematic Behavior Analysis (Falls, Aggression, Chases, Panic)
- Perimeter & Tripwire Zone Monitoring
"""

from .detection.human_detector import HumanDetector
from .detection.weapon_detector import WeaponDetector
from .tracking.tracker import PersonTracker
from .behavior.loitering_detector import LoiteringDetector
from .behavior.behavior_analyzer import BehaviorAnalyzer
from .behavior.zone_monitor import ZoneMonitor
from .pose.pose_analyzer import PoseAnalyzer
from .crowd.crowd_analyzer import CrowdAnalyzer
from .vehicle.vehicle_analyzer import VehicleAnalyzer
from .objects.object_interaction import ObjectInteractionAnalyzer
from .anomaly.anomaly_engine import AnomalyEngine
from .safety.fire_smoke_detector import FireSmokeDetector
from .config.module_config import AIEngineConfig
from .capabilities import build_capability_matrix
from .utils import constants

__all__ = [
    "HumanDetector",
    "WeaponDetector",
    "PersonTracker",
    "LoiteringDetector",
    "BehaviorAnalyzer",
    "ZoneMonitor",
    "PoseAnalyzer",
    "CrowdAnalyzer",
    "VehicleAnalyzer",
    "ObjectInteractionAnalyzer",
    "AnomalyEngine",
    "FireSmokeDetector",
    "AIEngineConfig",
    "build_capability_matrix",
    "constants",
]
