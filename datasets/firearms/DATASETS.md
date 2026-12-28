# Verified Firearm & Weapon Detection Datasets (YOLOv8)

> **Note:** Large image archives could not be downloaded inside the offline agent sandbox. Use the verified sources below or run `download_dataset.py` in your normal terminal (with internet access) to populate `datasets/firearms/`.

---

## 1. University of Granada — `OD-WeaponDetection` (Best Peer-Reviewed Baseline)
- **Repository:** https://github.com/ari-dasci/OD-WeaponDetection
- **License:** CC BY-SA 4.0 (open academic/commercial with attribution & share-alike)
- **Includes:**
  - **Pistol Detection:** ~3,000 images of handguns/pistols
  - **Knife Detection:** ~2,078 images of knives
  - **Sohas Multi-Class:** ~5,000 train / ~857 test images (`pistol`, `knife`, plus hard-negative everyday objects `smartphone`, `bill`, `purse`, `card` to drastically cut false positives!)
- **Download command (normal terminal):**
  ```powershell
  python datasets/firearms/download_dataset.py --source ugr
  ```
- *(Note: raw UGR annotations may need conversion to YOLO `.txt` format — see mirrored YOLOv8 exports on Roboflow Universe or Dataset Ninja.)*

---

## 2. Kaggle YOLOv8-Ready Datasets (Pre-Formatted `.jpg` + `.txt`)
Requires Kaggle CLI (`pip install kaggle`) and `~/.kaggle/kaggle.json` API token.

| Dataset | Kaggle Slug | Notes |
| --- | --- | --- |
| **Gun Dataset YOLOv8** | `mohamedgamal0/gun-dataset-yolo-v8` | Real-world firearm scenarios formatted for YOLOv8 |
| **Weapon Detection Dataset (YOLOv5/v8)** | `ashishkumarsingh/weapon-detection-dataset-for-yolov5` | ~4,000 images of handguns & knives |
| **Weapon Detection** | `odins0n/weapon-detection` | Beginner-friendly YOLO-annotated weapon dataset |

**Download command (normal terminal):**
```powershell
python datasets/firearms/download_dataset.py --source kaggle --slug mohamedgamal0/gun-dataset-yolo-v8
```

---

## 3. Roboflow Universe (Instant YOLOv8 Export + `data.yaml`)
Visit https://universe.roboflow.com and search:
- **`Weapon Detection using YOLOv8`** (handguns, shotguns, rifles, knives)
- **`Guns Dataset`** (`yolo-xkggu` — handgun & rifle perspectives)
- **`CCTV Weapon Detection`** (low-res surveillance-angle footage — best for CCTV!)
- Export format: choose **YOLOv8** → download ZIP → extract into `datasets/firearms/`.

---

## 4. Reference GitHub Repositories (YOLOv8 Training / Integration)
- https://github.com/JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8
- https://github.com/aiformankind/gun-detection
- https://github.com/emirsahin1/YoloV7-Weapon-Detection-Model

---

## Expected Folder Layout for Training
After downloading and extracting, verify the layout matches [dataset.yaml](../../ai_engine/models/firearms/dataset.yaml):
```text
datasets/firearms/
├── images/
│   ├── train/    (*.jpg, *.png)
│   └── val/      (*.jpg, *.png)
└── labels/
    ├── train/    (*.txt — class cx cy w h, normalized 0–1)
    └── val/      (*.txt)
```

Then validate & train:
```powershell
python ai_engine/models/firearms/train_firearm_model.py --check-only
python ai_engine/models/firearms/train_firearm_model.py --epochs 50 --imgsz 640 --batch 16
```
