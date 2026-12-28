"""
Honest Runtime Capability Matrix for TRINETRA AI.

Classifies every requested computer vision capability strictly as one of:
- FULLY_IMPLEMENTED      (working and verified in code + tests)
- PARTIALLY_IMPLEMENTED  (subset works today; optional weights or models needed for full scope)
- EXPERIMENTAL           (heuristic / indicator only; requires human verification)
- NOT_IMPLEMENTED        (not built / required model or package not installed)
"""
from typing import Any, Dict, List


FULLY = "FULLY_IMPLEMENTED"
PARTIAL = "PARTIALLY_IMPLEMENTED"
EXPERIMENTAL = "EXPERIMENTAL"
MISSING = "NOT_IMPLEMENTED"


def build_capability_matrix(
    weapon_custom_loaded: bool = False,
    pose_loaded: bool = False,
    fire_custom_loaded: bool = False,
    fire_heuristic_enabled: bool = False,
) -> List[Dict[str, Any]]:
    return [
        {
            "category": "1. Object Detection",
            "status": PARTIAL if not weapon_custom_loaded else PARTIAL,
            "implemented": [
                "Humans/pedestrians, cars, motorcycles, bicycles, buses, trucks, trains, airplanes",
                "Animals (bird, cat, dog, horse, sheep, cow)",
                "Bags/luggage (backpack, handbag, suitcase)",
                "Items (bottle, laptop, tv/monitor, keyboard, mouse, cell phone)",
                "Furniture (chair, couch, bed, dining table)",
                "Traffic signals & stop signs",
                "COCO weapon-like objects (knife, baseball bat, scissors)",
                *(["Custom firearm classes (weapons.pt loaded)"] if weapon_custom_loaded else []),
            ],
            "missing": [
                *([] if weapon_custom_loaded else ["Firearms/guns (requires ai_engine/models/weapons.pt)"]),
                "Fire/smoke (requires fire_smoke.pt), number plates, helmets/PPE, doors/windows, road signs beyond stop sign",
            ],
        },
        {
            "category": "2. Human Activity Detection",
            "status": PARTIAL,
            "implemented": [
                "Running/sprinting, falling, standing/moving speed via track kinematics",
                *([
                    "Standing, sitting, lying down, bending, squatting/kneeling, raising hands (via YOLOv8-Pose)"
                ] if pose_loaded else []),
            ],
            "missing": [
                "Fine-grained 3D/temporal activities (dancing, exercising, clapping, waving, crawling, climbing, door open/close) — requires SlowFast / VideoMAE",
                *([] if pose_loaded else ["Posture activities require ai_engine/models/yolov8n-pose.pt"]),
            ],
        },
        {
            "category": "3. Human Body Movement Analysis",
            "status": PARTIAL if pose_loaded else MISSING,
            "implemented": [
                "17 COCO keypoints, elbow/knee/hip joint angles, torso inclination, orientation, stride proxy, skeleton overlay"
            ] if pose_loaded else [],
            "missing": [
                "Full gait analysis, limping/tremor indicators, range-of-motion clinical tracking"
                + ("" if pose_loaded else " (drop yolov8n-pose.pt into ai_engine/models/ to enable keypoints)")
            ],
        },
        {
            "category": "4. Human Behaviour Analysis",
            "status": PARTIAL,
            "implemented": [
                "Loitering (dwell + pacing envelope + occlusion continuity)",
                "Running, aggressive closing convergence, fight/altercation indicators, target-directed pursuit/chase",
                "Restricted-area entry, perimeter/tripwire crossing, unattended baggage indicators",
                "Observable-only reporting (no criminal-intent labeling)",
            ],
            "missing": [
                "Tailgating turnstile logic, object hiding/shoplifting indicators, complex multi-person sequence classification",
            ],
        },
        {
            "category": "5. Face & Head Analysis",
            "status": MISSING,
            "implemented": [],
            "missing": [
                "Face detection/recognition/matching, head pose, gaze, blinking, yawning, drowsiness (requires MediaPipe / InsightFace / dedicated models; not installed)",
            ],
        },
        {
            "category": "6. Hand & Finger Movement Analysis",
            "status": MISSING,
            "implemented": [],
            "missing": [
                "21-keypoint hand/finger tracking, gestures, sign language (requires MediaPipe Hands; not installed)",
            ],
        },
        {
            "category": "7. Human Interaction Analysis",
            "status": PARTIAL,
            "implemented": [
                "Close physical altercation/fight indicators, rapid approach/convergence, chasing, group gathering & dispersal",
            ],
            "missing": [
                "Semantic gestures (handshakes, hugging, hand-holding, carrying another person, helping stand) — requires action-recognition model",
            ],
        },
        {
            "category": "8. Vehicle Detection & Movement Analysis",
            "status": PARTIAL,
            "implemented": [
                "Independent vehicle tracking (persistent IDs), classification & cumulative counting",
                "Speed (px/s), acceleration, sudden braking & sudden stop indicators",
                "Wrong-way driving (configurable flow vector), stationary/parking dwell, collision indicator, congestion level",
            ],
            "missing": [
                "ANPR/number plate OCR (EasyOCR/PaddleOCR not installed), lane detection, red-light violation, calibrated km/h speed, seatbelt/phone/driver drowsiness",
            ],
        },
        {
            "category": "9. Crowd Behaviour & Movement Analysis",
            "status": FULLY,
            "implemented": [
                "People counting, normalized density level, avg/max speed, dominant flow direction",
                "Gathering/dispersal, opposite-direction flow, linear queue detection, bottleneck/congestion",
                "Stampede-risk indicator (requires verification) & optional downscaled Farneback optical flow",
            ],
            "missing": [
                "Long-horizon crowd trajectory forecasting / evacuation route simulation",
            ],
        },
        {
            "category": "10. Fall & Emergency Detection",
            "status": PARTIAL,
            "implemented": [
                "Human fall / horizontal collapse detection (median-smoothed aspect ratio + stationary check)",
                "Fight / crowd panic alerts, all tagged as alerts requiring verification",
                *(["Custom YOLOv8 fire/smoke model"] if fire_custom_loaded else []),
                *(["EXPERIMENTAL HSV fire/smoke heuristic indicator"] if (fire_heuristic_enabled and not fire_custom_loaded) else []),
            ],
            "missing": [
                *([] if fire_custom_loaded else ["Trained fire/smoke neural detector (requires ai_engine/models/fire_smoke.pt)"]),
                "Explosion visual classifier, blocked-exit detector, person-trapped classifier",
            ],
        },
        {
            "category": "11. Anomaly Detection",
            "status": FULLY,
            "implemented": [
                "Rolling per-camera EMA/variance baseline with z-score deviation on person count, vehicle count, crowd speed, motion energy",
                "Explicit OBSERVED_EVENT vs UNCERTAIN_ANOMALY classification",
                "Low-light / nighttime human activity indicator",
            ],
            "missing": [
                "Deep autoencoder / spatiotemporal video anomaly model for fine-grained scene deviations",
            ],
        },
        {
            "category": "12. Zone & Area Monitoring",
            "status": FULLY,
            "implemented": [
                "Dynamic resolution-independent polygon restricted zones & virtual tripwires (REST API configurable)",
                "Foot-point ground-plane containment, loitering dwell per zone, intrusion alerts, stale-violator cleanup",
            ],
            "missing": [
                "Direction-filtered tripwire entry/exit counting & per-zone vehicle occupancy rules",
            ],
        },
        {
            "category": "13. Object Interaction Analysis",
            "status": PARTIAL,
            "implemented": [
                "Portable bag/item tracking, unattended baggage indicator, object appearance/disappearance",
                "Person-object proximity, approached/picked-up & placed/left indicators (observable only)",
            ],
            "missing": [
                "Fine-grained throwing/hiding/exchange classification via hand-object pose model",
            ],
        },
        {
            "category": "14. Real-Time Multi-Object Tracking",
            "status": FULLY,
            "implemented": [
                "Independent 8-state Kalman Filter + 2-stage Hungarian IoU trackers (ByteTrack-style) for people and vehicles",
                "Unique persistent IDs, trajectories, speeds, direction changes, brief occlusion handling, duplicate-alert cooldowns",
            ],
            "missing": [
                "Cross-camera Re-Identification (Re-ID) appearance embeddings",
            ],
        },
        {
            "category": "15. Advanced Video Understanding",
            "status": PARTIAL,
            "implemented": [
                "Temporal image/video upload analysis endpoint with frame sampling, multi-module summary & event timeline",
            ],
            "missing": [
                "SlowFast / VideoMAE / ST-GCN end-to-end temporal action recognition & natural-language video summarization",
            ],
        },
        {
            "category": "16. Real-Time Alert System",
            "status": PARTIAL,
            "implemented": [
                "Real-time DB-persisted alerts with ID, timestamp, camera, zone, track ID, confidence, description, JPEG snapshot, severity & WebSocket push",
            ],
            "missing": [
                "Automatic short MP4 video clip attachment per alert",
            ],
        },
        {
            "category": "17. AI Analytics Dashboard",
            "status": FULLY,
            "implemented": [
                "Live feeds, bounding boxes, trajectories, alerts, analytics charts, searchable records, camera map, 3D LiveSphere, Settings training studio, AI Insights lab",
            ],
            "missing": [],
        },
        {
            "category": "18. Technical Stack & Architecture",
            "status": PARTIAL,
            "implemented": [
                "Python, PyTorch, YOLOv8, OpenCV, NumPy, SciPy, Kalman-IoU tracker, Optical Flow, Django 5 + DRF + Channels, React 19, PostgreSQL/SQLite, Docker/Nginx",
                "Modular per-component toggles, Lite/Balanced/Accurate presets, live webcam/RTSP/browser/image/video inputs",
            ],
            "missing": [
                "FastAPI, MongoDB, MediaPipe, SlowFast, VideoMAE, ST-GCN, ONNX Runtime / OpenVINO (not installed in this environment)",
            ],
        },
        {
            "category": "19. Model Performance & Accuracy",
            "status": PARTIAL,
            "implemented": [
                "Confidence scores on detections/alerts, configurable thresholds, runtime FPS & latency telemetry, benchmark scripts, no fabricated accuracy claims",
            ],
            "missing": [
                "Automated labeled evaluation benchmark measuring precision/recall/FP/FN across lighting/angles/occlusion",
            ],
        },
        {
            "category": "20. Fire/Smoke Heuristic Fallback",
            "status": EXPERIMENTAL,
            "implemented": [
                "Opt-in HSV flame/haze ratio indicator (disabled by default; strictly tagged experimental=True)",
            ],
            "missing": [
                "Trained neural fire/smoke model weights (ai_engine/models/fire_smoke.pt)",
            ],
        },
    ]
