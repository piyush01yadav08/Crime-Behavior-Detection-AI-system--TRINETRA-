import os
import sys
import time

print("[0] Starting Phase 2 Verification Script...", flush=True)

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

os.environ["FORCE_SQLITE"] = "true"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.settings")
t_dj_start = time.perf_counter()
import django
django.setup()
from django.conf import settings
isolated_test_db = os.path.join(backend_dir, "test_isolated_perf.db")
settings.DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": isolated_test_db,
    }
}
settings.ACTIVE_DB_DIALECT = "sqlite"
t_dj_end = time.perf_counter()
print(f"[1] Django initialized in {t_dj_end - t_dj_start:.2f} s", flush=True)

import psutil
import json
import numpy as np
from surveillance.services.stream_service import stream_service
from surveillance.services.ai_engine_service import ai_engine_service

# 1. Cold Start: First frame
print("[2] Requesting first frame from StreamService...", flush=True)
stream_service.mode = "simulated"
t_gen_start = time.perf_counter()
gen = stream_service.generate_frames("CAM-02")
first_chunk = next(gen)
t_first_frame = time.perf_counter() - t_gen_start
print(f"[3] First frame received in {t_first_frame:.4f} s (bytes: {len(first_chunk)})", flush=True)

# 2. Model Readiness
print("[4] Checking background AI model loading...", flush=True)
t_load_start = time.perf_counter()
is_ready = ai_engine_service.detector.wait_until_loaded(timeout=35.0)
t_load_end = time.perf_counter() - t_load_start
print(f"[5] Model ready: {is_ready} (status: {ai_engine_service.detector.status}) in {t_load_end:.2f} s", flush=True)

# 3. First inference
print("[6] Waiting for AI inference worker cycle...", flush=True)
ctx = ai_engine_service.get_context("CAM-02")
t_inf_start = time.perf_counter()
for _ in range(40):
    time.sleep(0.1)
    if ctx.last_inference_timestamp > 0:
        break
t_inf_end = time.perf_counter() - t_inf_start
print(f"[7] AI inference active! First inference took {t_inf_end:.2f} s (latency: {ctx.last_inference_latency_ms} ms)", flush=True)

# 4. Measure 6 seconds of Simulated CCTV
print("[8] Measuring steady-state Simulated CCTV stream (6s)...", flush=True)
proc = psutil.Process()
proc.cpu_percent(interval=None)

frame_count_sim = 0
latencies_sim = []
t_sim_start = time.perf_counter()
deadline_sim = t_sim_start + 6.0

while time.perf_counter() < deadline_sim:
    chunk = next(gen)
    frame_count_sim += 1
    latencies_sim.append(stream_service._latest_latency_ms)

t_sim_dur = time.perf_counter() - t_sim_start
cpu_sim = proc.cpu_percent(interval=None)
ram_sim = round(proc.memory_info().rss / (1024 * 1024), 2)
disp_fps_sim = round(frame_count_sim / t_sim_dur, 2)
ai_fps_sim = ctx.inference_fps
ai_lat_sim = ctx.last_inference_latency_ms

print(f" -> Simulated CCTV: Display {disp_fps_sim} FPS | AI {ai_fps_sim} FPS | Latency: {np.mean(latencies_sim):.1f} ms | CPU: {cpu_sim:.1f}% | RAM: {ram_sim} MB", flush=True)

# 5. Switch to Webcam
print("[9] Switching to Webcam mode...", flush=True)
t_sw = time.perf_counter()
stream_service.set_mode("webcam")
t_sw_dur = (time.perf_counter() - t_sw) * 1000
print(f" -> Mode switched to webcam in {t_sw_dur:.1f} ms", flush=True)

# 6. Measure 6 seconds of Webcam
print("[10] Measuring steady-state Webcam stream (6s)...", flush=True)
gen_cam = stream_service.generate_frames("CAM-02")
frame_count_cam = 0
latencies_cam = []
t_cam_start = time.perf_counter()
deadline_cam = t_cam_start + 6.0

while time.perf_counter() < deadline_cam:
    chunk = next(gen_cam)
    frame_count_cam += 1
    latencies_cam.append(stream_service._latest_latency_ms)

t_cam_dur = time.perf_counter() - t_cam_start
cpu_cam = proc.cpu_percent(interval=None)
ram_cam = round(proc.memory_info().rss / (1024 * 1024), 2)
disp_fps_cam = round(frame_count_cam / t_cam_dur, 2)
ai_fps_cam = ctx.inference_fps
ai_lat_cam = ctx.last_inference_latency_ms

print(f" -> Physical Webcam: Display {disp_fps_cam} FPS | AI {ai_fps_cam} FPS | Latency: {np.mean(latencies_cam):.1f} ms | CPU: {cpu_cam:.1f}% | RAM: {ram_cam} MB", flush=True)

stream_service.stop()

results = {
    "first_frame_time_s": round(t_first_frame, 4),
    "model_load_time_s": round(t_load_end, 2),
    "time_to_first_inference_s": round(t_inf_end, 2),
    "simulated": {
        "displayed_fps": disp_fps_sim,
        "ai_inference_fps": ai_fps_sim,
        "ai_latency_ms": ai_lat_sim,
        "avg_latency_ms": round(float(np.mean(latencies_sim)), 1),
        "peak_latency_ms": round(float(np.max(latencies_sim)), 1),
        "cpu_percent": round(cpu_sim, 1),
        "ram_mb": ram_sim,
    },
    "webcam": {
        "displayed_fps": disp_fps_cam,
        "ai_inference_fps": ai_fps_cam,
        "ai_latency_ms": ai_lat_cam,
        "avg_latency_ms": round(float(np.mean(latencies_cam)), 1),
        "peak_latency_ms": round(float(np.max(latencies_cam)), 1),
        "cpu_percent": round(cpu_cam, 1),
        "ram_mb": ram_cam,
    }
}
os.makedirs("scripts/benchmarks/results", exist_ok=True)
with open("scripts/benchmarks/results/verified_phase2_metrics.json", "w") as fp:
    json.dump(results, fp, indent=2)

print("[11] Phase 2 Verification Complete! Results saved to scripts/benchmarks/results/verified_phase2_metrics.json", flush=True)
