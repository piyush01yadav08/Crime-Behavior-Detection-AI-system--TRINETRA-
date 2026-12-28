# Firearm Detection Model Setup (`ai_engine/models/firearms/`)

TRINETRA's `WeaponDetector` automatically supports custom firearm YOLO weights (`handgun`, `pistol`, `rifle`, `shotgun`, `knife`). Standard COCO `yolov8s.pt` only covers `knife`, `baseball bat`, and `scissors` — **it cannot detect firearms**.

> No fake/dummy `.pt` weights are generated in this repo. Use one of the two real options below to produce `ai_engine/models/weapons.pt`.

---

## Option A — Use Pretrained Firearm YOLOv8 Weights (Fastest)
1. Download a real YOLOv8 firearm/weapon detection `.pt` checkpoint trained on public firearm datasets (e.g., from **Roboflow Universe**, **Hugging Face**, or **Kaggle** — verify license and accuracy on your camera angles).
2. Save it to:
   ```text
   ai_engine/models/weapons.pt
   ```
3. Enable it in `.env`:
   ```env
   WEAPON_MODEL_PATH=ai_engine/models/weapons.pt
   WEAPON_CONFIDENCE_THRESHOLD=0.55
   ```
4. Restart the backend. `GET /api/v1/stream/ai/status` will automatically switch to:
   ```json
   "weaponDetector": {
     "status": "custom_ready",
     "customModelLoaded": true,
     "firearmDetectionAvailable": true
   }
   ```

---

## Option B — Train Your Own Model (`train_firearm_model.py`)
1. Place a labeled YOLO-format firearm dataset under `datasets/firearms/`:
   ```text
   datasets/firearms/
     images/train/   # *.jpg, *.png
     images/val/     # *.jpg, *.png
     labels/train/   # *.txt (class cx cy w h, normalized 0-1)
     labels/val/     # *.txt
   ```
   Match the class IDs in `dataset.yaml` (or update `names:` to match your dataset).

2. Verify the dataset:
   ```powershell
   python ai_engine/models/firearms/train_firearm_model.py --check-only
   ```

3. Train (fine-tunes `ai_engine/models/yolov8s.pt`; GPU or Google Colab strongly recommended):
   ```powershell
   python ai_engine/models/firearms/train_firearm_model.py --epochs 50 --imgsz 640 --batch 16
   ```
   This automatically copies the best checkpoint to `ai_engine/models/weapons.pt` and prints validation `mAP50`, `mAP50-95`, `Precision`, and `Recall`.

4. Set `WEAPON_MODEL_PATH=ai_engine/models/weapons.pt` in `.env` and restart the backend.
