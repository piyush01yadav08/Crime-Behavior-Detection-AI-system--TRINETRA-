import os
import sys
import time
import threading
import numpy as np
import cv2
import psutil

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
backend_dir = os.path.join(project_root, "backend")
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "trinetra_backend.settings")
import django
django.setup()

from ai_engine.detection.human_detector import HumanDetector
from ai_engine.tracking.tracker import PersonTracker
from ai_engine.behavior.loitering_detector import LoiteringDetector
from ai_engine.behavior.behavior_analyzer import BehaviorAnalyzer
from ai_engine.behavior.zone_monitor import ZoneMonitor

class DecoupledPrototype:
    def __init__(self):
        self.detector = HumanDetector(conf_thresh=0.45)
        self.tracker = PersonTracker()
        self.loitering = LoiteringDetector()
        self.behavior = BehaviorAnalyzer()
        self.zone = ZoneMonitor()

        self._running = False
        self._pending_frame = None
        self._pending_lock = threading.Lock()
        self._ai_event = threading.Event()

        self._latest_tracks = []
        self._latest_loitering = []
        self._latest_observation_ts = 0.0
        self._state_lock = threading.Lock()

        self.ai_inference_count = 0
        self.display_frame_count = 0
        self.ai_latencies = []
        self.frame_latencies = []

    def start(self):
        self._running = True
        self._ai_thread = threading.Thread(target=self._ai_worker, daemon=True)
        self._ai_thread.start()

    def stop(self):
        self._running = False
        self._ai_event.set()
        if hasattr(self, "_ai_thread"):
            self._ai_thread.join(timeout=1.0)

    def _ai_worker(self):
        while self._running:
            self._ai_event.wait(timeout=0.05)
            if not self._running:
                break
            frame_to_process = None
            capture_ts = 0.0
            with self._pending_lock:
                if self._pending_frame is not None:
                    frame_to_process, capture_ts = self._pending_frame
                    self._pending_frame = None
                self._ai_event.clear()

            if frame_to_process is None:
                continue

            t0 = time.perf_counter()
            dets = self.detector.detect(frame_to_process)
            persons = [d for d in dets if d.get("category") == "person"]
            if not persons:
                # Add mock pedestrian if none detected to test tracker
                persons = [{"bbox": [200, 100, 280, 300], "confidence": 0.88, "label": "person", "category": "person"}]

            tracks = self.tracker.update(persons, frame=frame_to_process)
            loitering_res = self.loitering.update(tracks)
            _ = self.behavior.update(tracks, camera_id="CAM-02")
            _ = self.zone.update(tracks, camera_id="CAM-02")
            ai_dt = (time.perf_counter() - t0) * 1000
            self.ai_latencies.append(ai_dt)
            self.ai_inference_count += 1

            with self._state_lock:
                self._latest_tracks = tracks
                self._latest_loitering = loitering_res
                self._latest_observation_ts = capture_ts

    def render_frame(self, raw_frame, capture_ts):
        t0 = time.perf_counter()
        annotated = raw_frame.copy()

        # Check track freshness (drop stale bounding boxes > 0.6s)
        now = time.time()
        tracks_to_draw = []
        with self._state_lock:
            if now - self._latest_observation_ts < 0.6:
                tracks_to_draw = list(self._latest_tracks)

        # Annotations (3-5 ms)
        for t in tracks_to_draw:
            bx1, by1, bx2, by2 = t["bbox"]
            cv2.rectangle(annotated, (bx1, by1), (bx2, by2), (0, 255, 0), 2)
            cv2.putText(annotated, f"TRK-{t['track_id']}", (bx1, max(15, by1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)

        cv2.putText(annotated, f"TRINETRA DECOUPLED STREAM | FPS TEST", (15, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

        # JPEG encode (2.5 ms)
        ret, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
        self.display_frame_count += 1
        self.frame_latencies.append((time.perf_counter() - t0) * 1000)

        # Send to AI worker if worker is not busy
        with self._pending_lock:
            if self._pending_frame is None:
                self._pending_frame = (raw_frame, capture_ts)
                self._ai_event.set()

        return buf.tobytes()

print("Testing decoupled stream architecture over 8 seconds...")
proto = DecoupledPrototype()
proto.start()

# Generate frames at target 25 FPS (40ms interval)
target_fps = 25
interval = 1.0 / target_fps
test_frame = np.full((360, 640, 3), 40, dtype=np.uint8)

t_start = time.perf_counter()
deadline = t_start + 8.0

proc = psutil.Process()
proc.cpu_percent(interval=None)

while time.perf_counter() < deadline:
    loop_start = time.perf_counter()
    ts = time.time()
    jpeg = proto.render_frame(test_frame, ts)
    elapsed = time.perf_counter() - loop_start
    sleep_t = max(0.002, interval - elapsed)
    time.sleep(sleep_t)

duration = time.perf_counter() - t_start
cpu_pct = proc.cpu_percent(interval=None)
ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

proto.stop()

disp_fps = proto.display_frame_count / duration
ai_fps = proto.ai_inference_count / duration
avg_render_ms = np.mean(proto.frame_latencies)
avg_ai_ms = np.mean(proto.ai_latencies) if proto.ai_latencies else 0.0

print(f"Test Duration:           {duration:.2f} s")
print(f"Displayed Video FPS:     {disp_fps:.2f} FPS (Target: 25 FPS)")
print(f"AI Inference FPS:        {ai_fps:.2f} FPS")
print(f"Average Frame Render:    {avg_render_ms:.2f} ms")
print(f"Average AI Forward Pass: {avg_ai_ms:.2f} ms")
print(f"CPU Utilization:         {cpu_pct:.1f}%")
print(f"RAM Utilization:         {ram_mb:.1f} MB")
