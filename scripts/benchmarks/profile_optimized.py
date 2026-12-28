import os
import sys
import time
import json
import psutil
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

def profile_stream(mode: str, duration: float = 8.0):
    stream_service.mode = mode
    proc = psutil.Process()
    proc.cpu_percent(interval=None)

    t_start = time.perf_counter()
    frame_count = 0
    first_frame_time = None
    latencies = []

    gen = stream_service.generate_frames("CAM-02")
    deadline = t_start + duration

    while time.perf_counter() < deadline:
        try:
            chunk = next(gen)
            now = time.perf_counter()
            if first_frame_time is None:
                first_frame_time = now - t_start
            frame_count += 1
            latencies.append(stream_service._latest_latency_ms)
        except StopIteration:
            break
        except Exception as e:
            print("Stream error:", e)
            break

    total_time = time.perf_counter() - t_start
    cpu_pct = proc.cpu_percent(interval=None)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    steady_time = total_time - (first_frame_time or 0.0)
    displayed_fps = round((frame_count - 1) / max(0.1, steady_time), 2) if frame_count > 1 else 0.0

    ctx = ai_engine_service.get_context("CAM-02")
    ai_fps = ctx.inference_fps
    ai_lat = ctx.last_inference_latency_ms

    return {
        "mode": mode,
        "time_to_first_frame_s": round(first_frame_time or total_time, 3),
        "total_frames_received": frame_count,
        "displayed_fps": displayed_fps,
        "ai_inference_fps": ai_fps,
        "ai_latency_ms": ai_lat,
        "avg_frame_latency_ms": round(float(np.mean(latencies)), 1) if latencies else 0.0,
        "max_frame_latency_ms": round(float(np.max(latencies)), 1) if latencies else 0.0,
        "cpu_percent": round(cpu_pct, 1),
        "ram_mb": ram_mb,
    }

print("=================================================================")
print("      TRINETRA AI — OPTIMIZED PIPELINE PROFILING (PHASE 6 & 7)   ")
print("=================================================================")

# 1. Measure Simulated Mode
print("\n[1] Profiling Simulated CCTV Mode (8s)...")
sim_res = profile_stream("simulated", duration=8.0)
print(f"Simulated Mode:")
print(f" - Time to First Usable Frame: {sim_res['time_to_first_frame_s']} s")
print(f" - Displayed Video FPS:       {sim_res['displayed_fps']} FPS")
print(f" - AI Inference FPS:          {sim_res['ai_inference_fps']} FPS")
print(f" - AI Inference Latency:      {sim_res['ai_latency_ms']} ms")
print(f" - Average Frame Latency:     {sim_res['avg_frame_latency_ms']} ms")
print(f" - CPU Utilization:           {sim_res['cpu_percent']}%")
print(f" - Process RAM:               {sim_res['ram_mb']} MB")

# 2. Mode Switch Test (Live transition without reload)
print("\n[2] Testing Dynamic Mode Switch: simulated -> webcam -> simulated...")
t_switch_start = time.perf_counter()
success, msg = stream_service.set_mode("webcam")
t_to_webcam = time.perf_counter() - t_switch_start
print(f" - Switch to webcam: {success} ({msg}) in {t_to_webcam*1000:.1f}ms")

t_switch_start = time.perf_counter()
success, msg = stream_service.set_mode("simulated")
t_to_sim = time.perf_counter() - t_switch_start
print(f" - Switch to simulated: {success} ({msg}) in {t_to_sim*1000:.1f}ms")

# 3. Measure Webcam Mode
print("\n[3] Profiling Physical Webcam Mode (8s)...")
stream_service.set_mode("webcam")
webcam_res = profile_stream("webcam", duration=8.0)
print(f"Webcam Mode:")
print(f" - Time to First Usable Frame: {webcam_res['time_to_first_frame_s']} s")
print(f" - Displayed Video FPS:       {webcam_res['displayed_fps']} FPS")
print(f" - AI Inference FPS:          {webcam_res['ai_inference_fps']} FPS")
print(f" - AI Inference Latency:      {webcam_res['ai_latency_ms']} ms")
print(f" - Average Frame Latency:     {webcam_res['avg_frame_latency_ms']} ms")
print(f" - CPU Utilization:           {webcam_res['cpu_percent']}%")
print(f" - Process RAM:               {webcam_res['ram_mb']} MB")

stream_service.stop()

# Save comparison results
results = {
    "simulated_optimized": sim_res,
    "webcam_optimized": webcam_res,
}
os.makedirs("scripts/benchmarks/results", exist_ok=True)
with open("scripts/benchmarks/results/optimized_metrics.json", "w") as fp:
    json.dump(results, fp, indent=2)

print("\nOptimized profiling complete. Saved to scripts/benchmarks/results/optimized_metrics.json")
