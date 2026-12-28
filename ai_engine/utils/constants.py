"""
Canonical behavior labels and visual metadata shared across AI engine, backend APIs, and analytics.
"""

BEHAVIOR_LOITERING = "Loitering Pattern Confirmed"
BEHAVIOR_AGGRESSION = "Aggressive Interaction"
BEHAVIOR_FIGHT = "Fight / Altercation Detected"
BEHAVIOR_PURSUIT = "Pursuit / Chase Detection"
BEHAVIOR_RUNNING = "Running / Sprinting Detected"
BEHAVIOR_FALL = "Fall / Collapse Detected"
BEHAVIOR_CROWD_PANIC = "Crowd Panic Pattern"
BEHAVIOR_RESTRICTED_AREA = "Restricted Area Violation"
BEHAVIOR_WEAPON = "Weapon Detected"
BEHAVIOR_HELMET_VIOLATION = "Helmet / PPE Violation"

# Maps legacy or alternate strings to canonical names for analytics grouping
BEHAVIOR_ALIASES = {
    "Loitering Detection": BEHAVIOR_LOITERING,
    "Fall Detection": BEHAVIOR_FALL,
    "Crowd Panic Detection": BEHAVIOR_CROWD_PANIC,
    "Restricted Area Breach": BEHAVIOR_RESTRICTED_AREA,
    "Perimeter Breach": BEHAVIOR_RESTRICTED_AREA,
    "Virtual Tripwire Crossing": BEHAVIOR_RESTRICTED_AREA,
    "Fighting": BEHAVIOR_FIGHT,
    "Physical Altercation": BEHAVIOR_FIGHT,
    "Running": BEHAVIOR_RUNNING,
    "Sprinting": BEHAVIOR_RUNNING,
    "Chasing": BEHAVIOR_PURSUIT,
    "Weapon Detection": BEHAVIOR_WEAPON,
}

BEHAVIOR_COLOR_MAP = {
    BEHAVIOR_WEAPON: "#dc2626",
    BEHAVIOR_FIGHT: "#ef4444",
    BEHAVIOR_AGGRESSION: "#ef4444",
    BEHAVIOR_RESTRICTED_AREA: "#f97316",
    BEHAVIOR_RUNNING: "#fb923c",
    BEHAVIOR_LOITERING: "#f59e0b",
    BEHAVIOR_PURSUIT: "#38bdf8",
    BEHAVIOR_FALL: "#a855f7",
    BEHAVIOR_CROWD_PANIC: "#ec4899",
    BEHAVIOR_HELMET_VIOLATION: "#10b981",
}


def canonical_behavior(name: str) -> str:
    if not name:
        return "Unclassified Anomaly"
    return BEHAVIOR_ALIASES.get(name, name)
