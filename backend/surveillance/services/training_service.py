"""
Managed YOLOv8 Firearm / Weapon Model Training Service for TRINETRA AI.

Runs training as an isolated, cancellable subprocess (`train_firearm_model.py`),
captures live logs & validation metrics, supports YOLOv8 ZIP dataset uploads
(standard `images/train` and Roboflow `train/images` layouts), supports direct
`.pt` checkpoint uploads, and hot-reloads `ai_engine/models/weapons.pt` on completion.
"""
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections import deque
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

import yaml
from django.conf import settings

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ALLOWED_BASE_MODELS = ("yolov8n.pt", "yolov8s.pt")
ALLOWED_IMGSZ = (320, 416, 480, 640, 800)
ALLOWED_DEVICES = ("auto", "cpu", "0")
MAX_DATASET_ZIP_BYTES = 500 * 1024 * 1024  # 500 MB
MAX_WEIGHTS_BYTES = 200 * 1024 * 1024      # 200 MB
MAX_LOG_LINES = 300

# Regexes to parse real Ultralytics stdout lines
_EPOCH_RE = re.compile(r"(?:^|\s)(\d+)/(\d+)\s+\S+\s+")
_VAL_SUMMARY_RE = re.compile(
    r"^\s*all\s+\d+\s+\d+\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)"
)
_SCRIPT_METRICS_RE = re.compile(
    r"mAP50=([0-9.]+)\s*\|\s*mAP50-95=([0-9.]+)\s*\|\s*Precision=([0-9.]+)\s*\|\s*Recall=([0-9.]+)"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text).replace("\r", "").strip()


def _parse_class_names(yaml_path: Path) -> List[str]:
    if not yaml_path.is_file():
        return []
    try:
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        names = data.get("names", [])
        if isinstance(names, dict):
            return [str(v) for _, v in sorted(names.items(), key=lambda kv: int(kv[0]))]
        if isinstance(names, list):
            return [str(v) for v in names]
    except Exception as exc:
        logger.debug(f"Could not parse class names from {yaml_path}: {exc}")
    return []


class ModelTrainingService:
    def __init__(
        self,
        root_dir: Optional[Path] = None,
        dataset_dir: Optional[Path] = None,
        models_dir: Optional[Path] = None,
    ):
        self.root_dir = Path(root_dir) if root_dir else Path(settings.BASE_DIR).parent
        self.dataset_dir = Path(dataset_dir) if dataset_dir else (self.root_dir / "datasets" / "firearms")
        self.models_dir = Path(models_dir) if models_dir else (self.root_dir / "ai_engine" / "models")
        self.train_script = self.root_dir / "ai_engine" / "models" / "firearms" / "train_firearm_model.py"
        self.default_yaml = self.root_dir / "ai_engine" / "models" / "firearms" / "dataset.yaml"
        self.uploaded_yaml = self.dataset_dir / "dataset_uploaded.yaml"
        self.runtime_yaml = self.dataset_dir / "dataset_runtime.yaml"
        self.output_weights = self.models_dir / "weapons.pt"

        self._lock = threading.Lock()
        self._process: Optional[subprocess.Popen] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._stop_requested = False

        # Cached runtime environment probe (avoids slow torch/ultralytics imports on every poll)
        self._env_cache: Optional[Dict[str, Any]] = None
        self._env_cache_time = 0.0

        # Active / last job state
        self._state: str = "idle"  # idle | running | completed | failed | stopped
        self._config: Dict[str, Any] = {}
        self._started_at: Optional[float] = None
        self._finished_at: Optional[float] = None
        self._current_epoch: int = 0
        self._total_epochs: int = 0
        self._error: Optional[str] = None
        self._return_code: Optional[int] = None
        self._metrics: Dict[str, Any] = {}
        self._logs: deque = deque(maxlen=MAX_LOG_LINES)

    def _broadcast_status(self):
        try:
            from alerts.views import _broadcast_ws
            _broadcast_ws("training_status", self.get_status())
        except Exception:
            pass

    def get_environment_info(self, force_refresh: bool = False) -> Dict[str, Any]:
        now = time.time()
        if not force_refresh and self._env_cache and (now - self._env_cache_time) < 60.0:
            return dict(self._env_cache)

        info: Dict[str, Any] = {
            "pythonVersion": sys.version.split()[0],
            "cpuThreads": os.cpu_count() or 1,
            "pytorchVersion": None,
            "ultralyticsVersion": None,
            "cudaAvailable": False,
            "gpuName": None,
            "recommendedDevice": "cpu",
        }
        try:
            import torch
            info["pytorchVersion"] = torch.__version__
            info["cpuThreads"] = torch.get_num_threads()
            cuda_ok = bool(torch.cuda.is_available())
            info["cudaAvailable"] = cuda_ok
            if cuda_ok:
                info["gpuName"] = torch.cuda.get_device_name(0)
                info["recommendedDevice"] = "0"
        except Exception as exc:
            logger.debug(f"PyTorch probe error: {exc}")

        try:
            import ultralytics
            info["ultralyticsVersion"] = ultralytics.__version__
        except Exception as exc:
            logger.debug(f"Ultralytics probe error: {exc}")

        self._env_cache = info
        self._env_cache_time = now
        return dict(info)

    def _count_split(self, split: str) -> Tuple[int, int]:
        img_dir = self.dataset_dir / "images" / split
        lbl_dir = self.dataset_dir / "labels" / split
        images = sum(
            1 for p in img_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        ) if img_dir.is_dir() else 0
        labels = sum(
            1 for p in lbl_dir.rglob("*.txt") if p.is_file()
        ) if lbl_dir.is_dir() else 0
        return images, labels

    def get_active_yaml_path(self) -> Path:
        if self.uploaded_yaml.is_file():
            return self.uploaded_yaml
        return self.default_yaml

    def _ensure_runtime_yaml(self) -> Path:
        """Writes an absolute-path dataset YAML so Ultralytics resolves splits reliably."""
        source_yaml = self.get_active_yaml_path()
        names = _parse_class_names(source_yaml)
        if not names:
            names = ["handgun", "pistol", "rifle", "shotgun", "knife"]
        payload = {
            "path": str(self.dataset_dir.resolve()),
            "train": "images/train",
            "val": "images/val",
            "nc": len(names),
            "names": {i: n for i, n in enumerate(names)},
        }
        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_yaml.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        return self.runtime_yaml

    def get_dataset_info(self) -> Dict[str, Any]:
        train_imgs, train_lbls = self._count_split("train")
        val_imgs, val_lbls = self._count_split("val")
        active_yaml = self.get_active_yaml_path()
        classes = _parse_class_names(active_yaml)
        ready = train_imgs > 0 and train_lbls > 0 and val_imgs > 0 and val_lbls > 0
        reason = None
        if not ready:
            if train_imgs == 0 or train_lbls == 0:
                reason = "Training split is empty or unlabeled. Upload a YOLOv8 dataset ZIP."
            else:
                reason = "Validation split is empty or unlabeled. Include val/valid images and labels."
        return {
            "directory": str(self.dataset_dir),
            "ready": ready,
            "reason": reason,
            "trainImages": train_imgs,
            "trainLabels": train_lbls,
            "valImages": val_imgs,
            "valLabels": val_lbls,
            "classes": classes,
            "configFile": active_yaml.name if active_yaml.is_file() else None,
        }

    def get_models_info(self) -> Dict[str, Any]:
        base_models = []
        for name in ALLOWED_BASE_MODELS:
            path = self.models_dir / name
            if path.is_file():
                base_models.append({
                    "name": name,
                    "sizeMb": round(path.stat().st_size / (1024 * 1024), 2),
                })

        custom_exists = self.output_weights.is_file()
        custom_info = {
            "exists": custom_exists,
            "name": self.output_weights.name,
            "path": str(self.output_weights),
            "sizeMb": round(self.output_weights.stat().st_size / (1024 * 1024), 2) if custom_exists else 0.0,
            "modifiedAt": time.strftime(
                "%Y-%m-%dT%H:%M:%S", time.localtime(self.output_weights.stat().st_mtime)
            ) if custom_exists else None,
        }
        return {
            "baseModels": base_models,
            "customWeaponModel": custom_info,
        }

    def get_status(self) -> Dict[str, Any]:
        dataset = self.get_dataset_info()
        models = self.get_models_info()
        env = self.get_environment_info()

        try:
            from .ai_engine_service import ai_engine_service
            weapon_status = ai_engine_service.weapon_detector.get_status_info()
        except Exception:
            weapon_status = {"status": "unknown", "customModelLoaded": False, "firearmDetectionAvailable": False}

        with self._lock:
            is_running = self._state == "running" and self._process is not None and self._process.poll() is None
            elapsed = None
            if self._started_at is not None:
                end_t = self._finished_at if self._finished_at is not None else time.time()
                elapsed = round(max(0.0, end_t - self._started_at), 1)
            progress = 0.0
            if self._total_epochs > 0:
                progress = round(min(100.0, (self._current_epoch / self._total_epochs) * 100.0), 1)
            if self._state == "completed":
                progress = 100.0

            job = {
                "state": self._state,
                "isRunning": is_running,
                "config": dict(self._config),
                "currentEpoch": self._current_epoch,
                "totalEpochs": self._total_epochs,
                "progressPercent": progress,
                "elapsedSeconds": elapsed,
                "returnCode": self._return_code,
                "error": self._error,
                "metrics": dict(self._metrics),
                "logs": list(self._logs)[-120:],
            }

        return {
            "environment": env,
            "dataset": dataset,
            "models": models,
            "weaponDetector": weapon_status,
            "job": job,
        }

    def _append_log(self, line: str):
        clean = _strip_ansi(line)
        if not clean:
            return
        with self._lock:
            self._logs.append(clean)

            ep_match = _EPOCH_RE.search(clean)
            if ep_match:
                cur, tot = int(ep_match.group(1)), int(ep_match.group(2))
                if 1 <= cur <= tot and tot <= 500:
                    if self._total_epochs == 0 or tot == self._total_epochs:
                        self._current_epoch = max(self._current_epoch, cur)
                        self._total_epochs = tot

            script_m = _SCRIPT_METRICS_RE.search(clean)
            if script_m:
                self._metrics = {
                    "mAP50": float(script_m.group(1)),
                    "mAP50_95": float(script_m.group(2)),
                    "precision": float(script_m.group(3)),
                    "recall": float(script_m.group(4)),
                }
            else:
                val_m = _VAL_SUMMARY_RE.match(clean)
                if val_m:
                    try:
                        self._metrics = {
                            "precision": round(float(val_m.group(1)), 4),
                            "recall": round(float(val_m.group(2)), 4),
                            "mAP50": round(float(val_m.group(3)), 4),
                            "mAP50_95": round(float(val_m.group(4)), 4),
                        }
                    except ValueError:
                        pass

    def _monitor_process(self, proc: subprocess.Popen):
        try:
            if proc.stdout is not None:
                for raw_line in iter(proc.stdout.readline, ""):
                    if not raw_line:
                        break
                    self._append_log(raw_line)
            proc.wait()
        except Exception as exc:
            self._append_log(f"[Error] Training monitor exception: {exc}")
        finally:
            rc = proc.poll()
            reloaded = False
            with self._lock:
                self._finished_at = time.time()
                self._return_code = rc
                self._process = None
                if self._stop_requested:
                    self._state = "stopped"
                    self._error = None
                    self._logs.append("[Stopped] Training was cancelled by operator.")
                elif rc == 0 and self.output_weights.is_file():
                    self._state = "completed"
                    self._error = None
                    self._logs.append("[Completed] Training finished and weapons.pt is ready.")
                    reloaded = True
                else:
                    self._state = "failed"
                    self._error = f"Training process exited with code {rc}."
                    self._logs.append(f"[Failed] {self._error}")

            if reloaded:
                try:
                    from .ai_engine_service import ai_engine_service
                    status_info = ai_engine_service.reload_weapon_detector(str(self.output_weights))
                    self._append_log(f"[Reloaded] Live weapon detector status: {status_info.get('status')}")
                except Exception as exc:
                    self._append_log(f"[Warning] Could not hot-reload weapon detector: {exc}")

            self._broadcast_status()

    def start_training(self, params: Dict[str, Any]) -> Tuple[bool, str, int]:
        with self._lock:
            if self._state == "running" and self._process is not None and self._process.poll() is None:
                return False, "A training job is already running.", 409

        dataset_info = self.get_dataset_info()
        if not dataset_info["ready"]:
            return False, dataset_info["reason"] or "Dataset is not ready for training.", 400

        base_model = str(params.get("baseModel") or "yolov8s.pt").strip()
        if base_model not in ALLOWED_BASE_MODELS:
            return False, f"Invalid baseModel '{base_model}'. Allowed: {list(ALLOWED_BASE_MODELS)}", 400
        base_model_path = self.models_dir / base_model
        if not base_model_path.is_file():
            return False, f"Base model '{base_model}' not found on disk.", 400

        try:
            epochs = int(params.get("epochs", 50))
            imgsz = int(params.get("imgsz", 640))
            batch = int(params.get("batch", 16))
            patience = int(params.get("patience", 15))
        except (TypeError, ValueError):
            return False, "epochs, imgsz, batch, and patience must be integers.", 400

        if not (1 <= epochs <= 300):
            return False, "epochs must be between 1 and 300.", 400
        if imgsz not in ALLOWED_IMGSZ:
            return False, f"imgsz must be one of {list(ALLOWED_IMGSZ)}.", 400
        if not (1 <= batch <= 64):
            return False, "batch must be between 1 and 64.", 400
        if not (1 <= patience <= 100):
            return False, "patience must be between 1 and 100.", 400

        device = str(params.get("device") or "auto").strip().lower()
        if device not in ALLOWED_DEVICES:
            return False, f"device must be one of {list(ALLOWED_DEVICES)}.", 400

        if not self.train_script.is_file():
            return False, f"Training script missing: {self.train_script}", 500

        env_info = self.get_environment_info()
        if device == "0" and not env_info["cudaAvailable"]:
            return False, "CUDA GPU (device 0) is not available on this machine. Select 'auto' or 'cpu'.", 400

        yaml_path = self._ensure_runtime_yaml()

        cmd = [
            sys.executable,
            "-u",
            str(self.train_script),
            "--data", str(yaml_path),
            "--dataset-dir", str(self.dataset_dir),
            "--base-model", str(base_model_path),
            "--output", str(self.output_weights),
            "--epochs", str(epochs),
            "--imgsz", str(imgsz),
            "--batch", str(batch),
            "--device", device,
            "--patience", str(patience),
        ]

        sub_env = os.environ.copy()
        sub_env["PYTHONUNBUFFERED"] = "1"
        sub_env["PYTHONIOENCODING"] = "utf-8"

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.root_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=sub_env,
            )
        except Exception as exc:
            logger.error(f"Failed to start training subprocess: {exc}")
            return False, f"Failed to launch training process: {exc}", 500

        with self._lock:
            self._process = proc
            self._stop_requested = False
            self._state = "running"
            self._config = {
                "baseModel": base_model,
                "epochs": epochs,
                "imgsz": imgsz,
                "batch": batch,
                "patience": patience,
                "device": device,
            }
            self._started_at = time.time()
            self._finished_at = None
            self._current_epoch = 0
            self._total_epochs = epochs
            self._error = None
            self._return_code = None
            self._metrics = {}
            self._logs.clear()
            self._logs.append(f"[Started] base={base_model} epochs={epochs} imgsz={imgsz} batch={batch} device={device}")

            self._reader_thread = threading.Thread(target=self._monitor_process, args=(proc,), daemon=True)
            self._reader_thread.start()

        self._broadcast_status()
        return True, "Training job started.", 202

    def stop_training(self) -> Tuple[bool, str, int]:
        with self._lock:
            proc = self._process
            if proc is None or proc.poll() is not None:
                return False, "No training job is currently running.", 400
            self._stop_requested = True

        try:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        except Exception as exc:
            logger.warning(f"Error stopping training process: {exc}")
            return False, f"Could not stop training process: {exc}", 500

        return True, "Stop signal sent to training job.", 200

    @staticmethod
    def _classify_zip_member(parts: Tuple[str, ...]) -> Optional[Tuple[str, str, str]]:
        """
        Maps common YOLOv8 ZIP layouts into (kind, split, filename):
        - images/train/a.jpg  -> ('images', 'train', 'a.jpg')
        - labels/valid/a.txt  -> ('labels', 'val',   'a.txt')
        - train/images/a.jpg  -> ('images', 'train', 'a.jpg')
        - valid/labels/a.txt  -> ('labels', 'val',   'a.txt')
        """
        if not parts or any(p in ("..", "") for p in parts):
            return None
        lower = [p.lower() for p in parts]
        if "__macosx" in lower:
            return None
        filename = parts[-1]
        if filename.startswith("."):
            return None

        split_aliases = {"train": "train", "training": "train", "val": "val", "valid": "val", "validation": "val"}

        for idx in range(len(lower) - 2):
            a, b = lower[idx], lower[idx + 1]
            if a in ("images", "labels") and b in split_aliases:
                return a, split_aliases[b], filename
            if a in split_aliases and b in ("images", "labels"):
                return b, split_aliases[a], filename
        return None

    def import_dataset_zip(self, uploaded_file) -> Tuple[bool, Dict[str, Any], int]:
        with self._lock:
            if self._state == "running" and self._process is not None and self._process.poll() is None:
                return False, {"error": "Cannot replace dataset while training is running."}, 409

        filename = str(getattr(uploaded_file, "name", "") or "")
        if not filename.lower().endswith(".zip"):
            return False, {"error": "Dataset upload must be a .zip archive containing YOLOv8 images and labels."}, 400

        size = getattr(uploaded_file, "size", 0) or 0
        if size > MAX_DATASET_ZIP_BYTES:
            return False, {"error": f"Dataset archive exceeds {MAX_DATASET_ZIP_BYTES // (1024 * 1024)} MB limit."}, 400

        raw_bytes = uploaded_file.read()
        if not raw_bytes:
            return False, {"error": "Uploaded dataset archive is empty."}, 400

        try:
            zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
        except zipfile.BadZipFile:
            return False, {"error": "Invalid or corrupted ZIP archive."}, 400

        staged_files: List[Tuple[zipfile.ZipInfo, str, str, str]] = []
        yaml_member: Optional[zipfile.ZipInfo] = None

        with zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.filename.startswith("/") or (len(info.filename) >= 2 and info.filename[1] == ":"):
                    return False, {"error": f"Rejected unsafe archive entry: {info.filename}"}, 400

                posix = PurePosixPath(info.filename.replace("\\", "/"))
                if posix.is_absolute() or ".." in posix.parts:
                    return False, {"error": f"Rejected unsafe archive path: {info.filename}"}, 400

                if posix.name.lower() in ("data.yaml", "dataset.yaml") and "__macosx" not in [p.lower() for p in posix.parts]:
                    yaml_member = info
                    continue

                classified = self._classify_zip_member(posix.parts)
                if not classified:
                    continue
                kind, split, leaf = classified
                ext = Path(leaf).suffix.lower()
                if kind == "images" and ext not in IMAGE_EXTS:
                    continue
                if kind == "labels" and ext != ".txt":
                    continue
                staged_files.append((info, kind, split, leaf))

            if not staged_files:
                return (
                    False,
                    {
                        "error": (
                            "No YOLOv8 image/label files found in archive. Expected "
                            "images/train + labels/train + images/val + labels/val "
                            "(or Roboflow train/images + valid/images)."
                        )
                    },
                    400,
                )

            # Wipe existing splits cleanly before writing the new dataset
            for kind in ("images", "labels"):
                for split in ("train", "val"):
                    target_dir = self.dataset_dir / kind / split
                    if target_dir.exists():
                        shutil.rmtree(target_dir)
                    target_dir.mkdir(parents=True, exist_ok=True)

            counts = {"images_train": 0, "images_val": 0, "labels_train": 0, "labels_val": 0}
            for info, kind, split, leaf in staged_files:
                dest_dir = self.dataset_dir / kind / split
                dest = dest_dir / leaf
                with zf.open(info) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                counts[f"{kind}_{split}"] += 1

            # Extract class names if archive includes data.yaml / dataset.yaml
            if yaml_member is not None:
                try:
                    raw_yaml = zf.read(yaml_member).decode("utf-8", errors="replace")
                    parsed = yaml.safe_load(raw_yaml) or {}
                    names = parsed.get("names")
                    if isinstance(names, dict):
                        class_list = [str(v) for _, v in sorted(names.items(), key=lambda kv: int(kv[0]))]
                    elif isinstance(names, list):
                        class_list = [str(v) for v in names]
                    else:
                        class_list = []

                    if class_list:
                        normalized_yaml = {
                            "path": str(self.dataset_dir.resolve()),
                            "train": "images/train",
                            "val": "images/val",
                            "nc": len(class_list),
                            "names": {i: n for i, n in enumerate(class_list)},
                        }
                        self.uploaded_yaml.write_text(
                            yaml.safe_dump(normalized_yaml, sort_keys=False),
                            encoding="utf-8",
                        )
                except Exception as exc:
                    logger.warning(f"Could not parse uploaded data.yaml: {exc}")

        dataset_info = self.get_dataset_info()
        self._append_log(
            f"[Dataset] Imported {counts['images_train']} train imgs / {counts['labels_train']} lbls, "
            f"{counts['images_val']} val imgs / {counts['labels_val']} lbls."
        )
        return True, {"status": "uploaded", "imported": counts, "dataset": dataset_info}, 200

    def import_weights_file(self, uploaded_file) -> Tuple[bool, Dict[str, Any], int]:
        with self._lock:
            if self._state == "running" and self._process is not None and self._process.poll() is None:
                return False, {"error": "Cannot overwrite weights while training is running."}, 409

        filename = str(getattr(uploaded_file, "name", "") or "")
        if not filename.lower().endswith(".pt"):
            return False, {"error": "Weights upload must be a PyTorch/YOLOv8 .pt file."}, 400

        size = getattr(uploaded_file, "size", 0) or 0
        if size > MAX_WEIGHTS_BYTES:
            return False, {"error": f"Weights file exceeds {MAX_WEIGHTS_BYTES // (1024 * 1024)} MB limit."}, 400

        self.models_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.models_dir / ".weapons.pt.upload"
        written = 0
        try:
            with open(tmp_path, "wb") as dst:
                for chunk in uploaded_file.chunks():
                    dst.write(chunk)
                    written += len(chunk)
            if written == 0:
                tmp_path.unlink(missing_ok=True)
                return False, {"error": "Uploaded weights file is empty."}, 400
            shutil.move(str(tmp_path), str(self.output_weights))
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            return False, {"error": f"Failed to save weights file: {exc}"}, 500

        try:
            from .ai_engine_service import ai_engine_service
            weapon_status = ai_engine_service.reload_weapon_detector(str(self.output_weights))
        except Exception as exc:
            weapon_status = {"status": "reload_error", "error": str(exc)}

        self._append_log(f"[Weights] Uploaded {filename} ({written / (1024 * 1024):.2f} MB) to {self.output_weights.name}.")
        return True, {
            "status": "uploaded",
            "models": self.get_models_info(),
            "weaponDetector": weapon_status,
        }, 200


training_service = ModelTrainingService()
