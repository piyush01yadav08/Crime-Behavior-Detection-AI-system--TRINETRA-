import os
import sys
import time
import json
import psutil
import numpy as np

# Ensure backend root is in sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.settings")

def run_profiling():
    results = {}
    proc = psutil.Process()

    print("=================================================================")
    print("      TRINETRA AI — BASELINE PIPELINE PROFILING (PHASE 1)        ")
    print("=================================================================")

    # 1. Measure Backend Startup Time
    t0 = time.perf_counter()
    import django
    django.setup()
    from django.conf import settings
    t_django = time.perf_counter() - t0
    results["backend_setup_seconds"] = round(t_django, 4)
    print(f"[1] Backend Setup Time: {t_django:.4f} s")

    # 2. Measure Model Initialization Time
    t0 = time.perf_counter()
    from ai_engine.detection.human_detector import HumanDetector
    detector = HumanDetector(
        model_path=getattr(settings, "YOLO_MODEL_PATH", "ai_engine/models/yolov8n.pt"),
        conf_thresh=getattr(settings, "CONFIDENCE_THRESHOLD", 0.45),
    )
    t_model_init = time.perf_counter() - t0
    results["model_init_seconds"] = round(t_model_init, 4)
    print(f"[2] AI Model Init Time: {t_model_init:.4f} s (Loaded: {detector.is_loaded})")

    # 3. Measure Model Warm-up Time (First Inference)
    dummy_frame = np.zeros((360, 640, 3), dtype=np.uint8)
    t0 = time.perf_counter()
    _ = detector.detect(dummy_frame)
    t_model_warmup = time.perf_counter() - t0
    results["model_warmup_seconds"] = round(t_model_warmup, 4)
    print(f"[3] AI Model Warm-up (First Forward Pass): {t_model_warmup:.4f} s")

    # 4. Component-Level Benchmarking (30 frames)
    from ai_engine.tracking.tracker import PersonTracker
    from ai_engine.behavior.loitering_detector import LoiteringDetector
    from ai_engine.behavior.behavior_analyzer import BehaviorAnalyzer
    from ai_engine.behavior.zone_monitor import ZoneMonitor
    import cv2

    tracker = PersonTracker()
    loitering = LoiteringDetector()
    behavior = BehaviorAnalyzer()
    zone = ZoneMonitor()

    # Create synthetic test frame with realistic visuals
    w, h = 640, 360
    test_frame = np.full((h, w, 3), 40, dtype=np.uint8)
    cv2.rectangle(test_frame, (100, 100), (180, 300), (200, 150, 100), -1)
    cv2.circle(test_frame, (140, 80), 20, (220, 180, 150), -1)

    N = 30
    inference_times = []
    tracking_times = []
    behavior_times = []
    annotation_times = []
    jpeg_times = []

    print(f"\nBenchmarking individual pipeline stages over {N} frames...")
    for i in range(N):
        # Shift slightly for tracking
        curr_frame = test_frame.copy()
        shift = int(np.sin(i * 0.3) * 10)
        cv2.rectangle(curr_frame, (100 + shift, 100), (180 + shift, 300), (200, 150, 100), -1)

        # 6. Inference
        t_start = time.perf_counter()
        detections = detector.detect(curr_frame)
        inference_times.append((time.perf_counter() - t_start) * 1000)

        # 7. Tracking & Behavior
        person_detections = [d for d in detections if d.get("category") == "person"]
        if not person_detections:
            # Ensure at least 1 mock detection so tracker / loitering / behavior actually executes
            person_detections = [{"bbox": [100 + shift, 60, 180 + shift, 300], "confidence": 0.85, "label": "person", "category": "person"}]

        t_track_start = time.perf_counter()
        tracks = tracker.update(person_detections, frame=curr_frame)
        t_track_end = time.perf_counter()
        tracking_times.append((t_track_end - t_track_start) * 1000)

        t_behav_start = time.perf_counter()
        loitering_res = loitering.update(tracks)
        behav_res = behavior.update(tracks, camera_id="CAM-02")
        zone_res = zone.update(tracks, camera_id="CAM-02")
        t_behav_end = time.perf_counter()
        behavior_times.append((t_behav_end - t_behav_start) * 1000)

        # 8. Annotations
        t_annot_start = time.perf_counter()
        annotated = zone.annotate_frame(curr_frame)
        annotated = loitering.annotate_frame(annotated, loitering_res)
        annotated = behavior.annotate_frame(annotated)
        cv2.putText(annotated, "TRINETRA TEST HUD", (15, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
        t_annot_end = time.perf_counter()
        annotation_times.append((t_annot_end - t_annot_start) * 1000)

        # 9. JPEG Encoding
        t_jpeg_start = time.perf_counter()
        ret, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
        t_jpeg_end = time.perf_counter()
        jpeg_times.append((t_jpeg_end - t_jpeg_start) * 1000)

    results["avg_inference_ms"] = round(float(np.mean(inference_times)), 2)
    results["avg_tracking_ms"] = round(float(np.mean(tracking_times)), 2)
    results["avg_behavior_ms"] = round(float(np.mean(behavior_times)), 2)
    results["avg_annotation_ms"] = round(float(np.mean(annotation_times)), 2)
    results["avg_jpeg_encode_ms"] = round(float(np.mean(jpeg_times)), 2)
    total_cpu_frame_ms = (
        results["avg_inference_ms"] +
        results["avg_tracking_ms"] +
        results["avg_behavior_ms"] +
        results["avg_annotation_ms"] +
        results["avg_jpeg_encode_ms"]
    )
    results["total_per_frame_processing_ms"] = round(total_cpu_frame_ms, 2)
    results["max_theoretical_fps"] = round(1000.0 / max(1.0, total_cpu_frame_ms), 2)

    print(f"[6] Average AI Inference Time:      {results['avg_inference_ms']} ms")
    print(f"[7] Average Tracking Time:          {results['avg_tracking_ms']} ms")
    print(f"    Average Behavior Analysis Time:  {results['avg_behavior_ms']} ms")
    print(f"[8] Average Annotation & HUD Time:   {results['avg_annotation_ms']} ms")
    print(f"[9] Average JPEG Encoding Time:     {results['avg_jpeg_encode_ms']} ms")
    print(f"--> Total Serial Frame Compute:     {results['total_per_frame_processing_ms']} ms")
    print(f"--> Max Theoretical CPU FPS:        {results['max_theoretical_fps']} FPS")

    # 5. Measure Source Frame Acquisition Time
    from surveillance.services.stream_service import StreamService, ThreadedFrameGrabber
    svc = StreamService()

    # Synthetic generation
    sim_acq_times = []
    for _ in range(50):
        t0 = time.perf_counter()
        _ = svc._generate_synthetic_frame(is_fallback=False)
        sim_acq_times.append((time.perf_counter() - t0) * 1000)
    results["avg_sim_frame_acq_ms"] = round(float(np.mean(sim_acq_times)), 3)
    print(f"\n[5a] Simulated Frame Generation Time: {results['avg_sim_frame_acq_ms']} ms")

    # Physical camera test
    webcam_src = getattr(settings, "CAMERA_SOURCE", "0")
    src = int(webcam_src) if str(webcam_src).isdigit() else webcam_src
    print(f"[5b] Testing physical camera open & grabber on source {src}...")
    t_cam_open_start = time.perf_counter()
    grabber = ThreadedFrameGrabber(src=src, width=640, height=360)
    grabber.start()

    # Wait for grabber to connect or timeout
    webcam_connected = False
    for _ in range(30):
        time.sleep(0.1)
        if grabber.is_usable:
            webcam_connected = True
            break
    t_cam_warmup = time.perf_counter() - t_cam_open_start
    results["physical_cam_connected"] = webcam_connected
    results["physical_cam_warmup_seconds"] = round(t_cam_warmup, 3)
    print(f"     Physical camera connected: {webcam_connected} in {t_cam_warmup:.3f} s (Status: {grabber.status})")

    if webcam_connected:
        cam_acq_times = []
        for _ in range(30):
            t0 = time.perf_counter()
            f, ts = grabber.get_latest_frame()
            if f is not None:
                cam_acq_times.append((time.perf_counter() - t0) * 1000)
            time.sleep(0.01)
        results["avg_webcam_frame_acq_ms"] = round(float(np.mean(cam_acq_times)), 3) if cam_acq_times else 0.0
        print(f"     Physical camera frame retrieval latency: {results['avg_webcam_frame_acq_ms']} ms")
    else:
        results["avg_webcam_frame_acq_ms"] = None

    grabber.stop()
    del grabber

    # 10 & 11 & 12. Full Live Stream Streaming Performance
    # Measure Simulated Mode Stream for 8 seconds
    print("\n-------------------------------------------------------------")
    print("Measuring Live Stream Delivery: Simulated CCTV Mode (8s)...")
    sim_stream_results = profile_stream_delivery(mode="simulated", duration=8.0)
    results["simulated_mode"] = sim_stream_results
    print(f"Simulated Mode:")
    print(f" - Time to First Usable Frame: {sim_stream_results['time_to_first_frame_s']} s")
    print(f" - Delivered Stream FPS:       {sim_stream_results['delivered_fps']} FPS")
    print(f" - Average Frame Latency:      {sim_stream_results['avg_latency_ms']} ms")
    print(f" - CPU Utilization:            {sim_stream_results['cpu_percent']}%")
    print(f" - Process RAM:                {sim_stream_results['ram_mb']} MB")

    # Measure Webcam Mode Stream for 8 seconds
    print("\n-------------------------------------------------------------")
    print("Measuring Live Stream Delivery: Physical Webcam Mode (8s)...")
    webcam_stream_results = profile_stream_delivery(mode="webcam", duration=8.0)
    results["webcam_mode"] = webcam_stream_results
    print(f"Webcam Mode:")
    print(f" - Time to First Usable Frame: {webcam_stream_results['time_to_first_frame_s']} s")
    print(f" - Delivered Stream FPS:       {webcam_stream_results['delivered_fps']} FPS")
    print(f" - Average Frame Latency:      {webcam_stream_results['avg_latency_ms']} ms")
    print(f" - CPU Utilization:            {webcam_stream_results['cpu_percent']}%")
    print(f" - Process RAM:                {webcam_stream_results['ram_mb']} MB")

    print("\n=============================================================")
    print("Baseline profiling complete. Saving results to scripts/benchmarks/results/baseline_metrics.json")
    os.makedirs("scripts/benchmarks/results", exist_ok=True)
    with open("scripts/benchmarks/results/baseline_metrics.json", "w") as fp:
        json.dump(results, fp, indent=2)


def profile_stream_delivery(mode: str, duration: float = 8.0):
    from surveillance.services.stream_service import StreamService
    from surveillance.services.ai_engine_service import ai_engine_service
    import asyncio

    svc = StreamService()
    svc.mode = mode

    proc = psutil.Process()
    # Reset CPU measurement window
    proc.cpu_percent(interval=None)

    t_start = time.perf_counter()
    frame_count = 0
    first_frame_time = None
    latencies = []

    # Consume the synchronous generator via generate_frames (simulating HTTP consumer)
    gen = svc.generate_frames("CAM-02")

    deadline = t_start + duration
    while time.perf_counter() < deadline:
        try:
            chunk = next(gen)
            now = time.perf_counter()
            if first_frame_time is None:
                first_frame_time = now - t_start

            frame_count += 1
            # Read latest latency recorded in service
            latencies.append(svc._latest_latency_ms)
        except StopIteration:
            break
        except Exception as e:
            print("Consumer error:", e)
            break

    total_time = time.perf_counter() - t_start
    cpu_pct = proc.cpu_percent(interval=None)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    svc.stop()

    steady_state_time = total_time - (first_frame_time or 0.0)
    steady_state_fps = round((frame_count - 1) / max(0.1, steady_state_time), 2) if frame_count > 1 else 0.0

    return {
        "mode": mode,
        "time_to_first_frame_s": round(first_frame_time or total_time, 3),
        "total_frames_received": frame_count,
        "total_test_duration_s": round(total_time, 2),
        "delivered_fps": steady_state_fps,
        "avg_latency_ms": round(float(np.mean(latencies)), 1) if latencies else 0.0,
        "max_latency_ms": round(float(np.max(latencies)), 1) if latencies else 0.0,
        "cpu_percent": round(cpu_pct, 1),
        "ram_mb": ram_mb,
    }


if __name__ == "__main__":
    run_profiling()
