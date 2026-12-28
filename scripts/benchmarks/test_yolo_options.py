import os
import sys
import time
import numpy as np

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from ai_engine.detection.human_detector import HumanDetector
import cv2

detector = HumanDetector(model_path="ai_engine/models/yolov8n.pt", conf_thresh=0.45)
frame = np.full((360, 640, 3), 50, dtype=np.uint8)
cv2.rectangle(frame, (100, 100), (200, 320), (220, 180, 140), -1)
cv2.circle(frame, (150, 75), 25, (230, 190, 150), -1)

# Warmup
detector.detect(frame)

print("Comparing YOLOv8n inference configurations over 20 iterations:")
for imgsz in [640, (384, 640), 480, 384, 320]:
    times = []
    detections_found = 0
    for _ in range(20):
        t0 = time.perf_counter()
        results = detector.model(frame, imgsz=imgsz, verbose=False)
        dt = (time.perf_counter() - t0) * 1000
        times.append(dt)
        for r in results:
            if r.boxes is not None and len(r.boxes) > 0:
                detections_found += len(r.boxes)
    avg_t = np.mean(times)
    fps = 1000.0 / avg_t
    print(f"imgsz={str(imgsz):<12} | Avg Latency: {avg_t:6.2f} ms | FPS: {fps:5.2f} | Detections: {detections_found}")
