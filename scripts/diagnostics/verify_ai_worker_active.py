import os
import sys
import time
import json
import numpy as np

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.settings")
import django
django.setup()

from surveillance.services.stream_service import stream_service
from surveillance.services.ai_engine_service import ai_engine_service

print("Waiting for HumanDetector background loading to finish...")
t0 = time.perf_counter()
loaded = ai_engine_service.detector.wait_until_loaded(timeout=30.0)
load_time = time.perf_counter() - t0
print(f"HumanDetector loaded: {loaded} (Status: {ai_engine_service.detector.status}) in {load_time:.2f}s")

# Start stream service in simulated mode and consume for 8 seconds with active AI inference
stream_service.mode = "simulated"
gen = stream_service.generate_frames("CAM-02")

t_start = time.perf_counter()
frame_count = 0
latencies = []
deadline = t_start + 8.0

while time.perf_counter() < deadline:
    try:
        chunk = next(gen)
        frame_count += 1
        latencies.append(stream_service._latest_latency_ms)
    except StopIteration:
        break

total_time = time.perf_counter() - t_start
stream_service.stop()

ctx = ai_engine_service.get_context("CAM-02")
disp_fps = round(frame_count / total_time, 2)

print("\n--- Steady-State Performance with ACTIVE YOLO Inference ---")
print(f"Displayed Video FPS:     {disp_fps} FPS (Target: 25.0 FPS)")
print(f"AI Inference FPS:        {ctx.inference_fps} FPS")
print(f"AI Forward Pass Latency: {ctx.last_inference_latency_ms} ms")
print(f"Average Frame Age:       {np.mean(latencies):.1f} ms")
print(f"Peak Frame Age:          {np.max(latencies):.1f} ms")
print(f"Tracked Persons Count:   {len(ctx.latest_tracks)}")
print(f"Telemetry Status:        {ctx.latest_telemetry['ai_status']}")
