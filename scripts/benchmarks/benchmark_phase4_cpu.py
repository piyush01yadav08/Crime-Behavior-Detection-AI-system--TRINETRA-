import os
import sys
import time
import torch
import numpy as np
import cv2

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from ultralytics import YOLO

print("=================================================================")
print("      PHASE 4 & 5: MODEL INPUT RESOLUTION & CPU THREAD BENCHMARK ")
print("=================================================================")

model = YOLO(os.path.join(project_root, "ai_engine", "models", "yolov8n.pt"))

# Create realistic test scene at 640x360 with multiple subjects (near and far)
w, h = 640, 360
test_scene = np.full((h, w, 3), 45, dtype=np.uint8)
# Subject 1 (Large, near center)
cv2.rectangle(test_scene, (250, 120), (330, 320), (180, 140, 90), -1)
cv2.circle(test_scene, (290, 95), 22, (210, 170, 120), -1)
# Subject 2 (Medium, left)
cv2.rectangle(test_scene, (80, 150), (140, 300), (150, 120, 80), -1)
cv2.circle(test_scene, (110, 130), 18, (190, 150, 110), -1)
# Subject 3 (Small, distant background)
cv2.rectangle(test_scene, (500, 160), (530, 240), (130, 100, 70), -1)
cv2.circle(test_scene, (515, 150), 10, (170, 130, 90), -1)
# Vehicle (Car right)
cv2.rectangle(test_scene, (420, 220), (580, 310), (70, 90, 180), -1)

# Warmup
_ = model(test_scene, verbose=False)

# Part 1: Thread Count Tuning
print("\n--- Part 1: PyTorch CPU Thread Count Tuning (imgsz=640 default) ---")
for num_threads in [2, 4, 6, 8, 12]:
    torch.set_num_threads(num_threads)
    latencies = []
    for _ in range(15):
        t0 = time.perf_counter()
        _ = model(test_scene, verbose=False)
        latencies.append((time.perf_counter() - t0) * 1000)
    avg_l = float(np.mean(latencies))
    fps = 1000.0 / avg_l
    print(f"Threads: {num_threads:2d} | Avg Latency: {avg_l:6.2f} ms | FPS: {fps:5.2f}")

# Reset to optimal thread count (e.g. 6 or 8)
torch.set_num_threads(min(8, os.cpu_count() or 4))

# Part 2: Resolution & Input Tensor Dimension Benchmark
print("\n--- Part 2: Input Resolution & Class Filtering Benchmark ---")
configs = [
    {"name": "Default (640x640 pad)", "imgsz": 640, "classes": None},
    {"name": "Aspect 16:9 (384x640)", "imgsz": (384, 640), "classes": None},
    {"name": "Square 480 (480x480)", "imgsz": 480, "classes": None},
    {"name": "Square 384 (384x384)", "imgsz": 384, "classes": None},
    {"name": "Aspect 16:9 + Filtered Classes", "imgsz": (384, 640), "classes": [0, 1, 2, 3, 5, 7]},
    {"name": "Aspect (288x512) Fast", "imgsz": (288, 512), "classes": [0, 1, 2, 3, 5, 7]},
]

for cfg in configs:
    imgsz = cfg["imgsz"]
    classes = cfg["classes"]
    latencies = []
    tensor_shape = None
    box_count = 0

    for i in range(15):
        t0 = time.perf_counter()
        kwargs = {"verbose": False, "imgsz": imgsz}
        if classes is not None:
            kwargs["classes"] = classes
        results = model(test_scene, **kwargs)
        dt = (time.perf_counter() - t0) * 1000
        latencies.append(dt)
        if i == 0 and len(results) > 0:
            tensor_shape = results[0].orig_shape
            if results[0].boxes is not None:
                box_count = len(results[0].boxes)

    avg_l = float(np.mean(latencies))
    min_l = float(np.min(latencies))
    fps = 1000.0 / avg_l
    print(f"{cfg['name']:<32} | Latency: {avg_l:5.1f} ms (min {min_l:5.1f} ms) | FPS: {fps:5.1f} | Detections: {box_count}")

print("\nBenchmark complete.")
