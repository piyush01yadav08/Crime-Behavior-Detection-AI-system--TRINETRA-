"""
YOLOv8 Firearm & Weapon Detection Transfer-Learning Script for TRINETRA AI.

Fine-tunes `ai_engine/models/yolov8s.pt` on a labeled YOLO-format firearm dataset
located at `datasets/firearms/` and exports the best trained checkpoint to
`ai_engine/models/weapons.pt` (automatically loaded by `WeaponDetector`).

Usage:
    # Verify dataset readiness without training
    python ai_engine/models/firearms/train_firearm_model.py --check-only

    # Train (auto-selects CUDA GPU if available, otherwise CPU)
    python ai_engine/models/firearms/train_firearm_model.py --epochs 50 --imgsz 640 --batch 16
"""
import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Tuple

HERE = Path(__file__).resolve().parent
MODELS_DIR = HERE.parent
ROOT_DIR = MODELS_DIR.parent.parent
DEFAULT_DATA_YAML = HERE / "dataset.yaml"
DEFAULT_BASE_MODEL = MODELS_DIR / "yolov8s.pt"
DEFAULT_OUTPUT_MODEL = MODELS_DIR / "weapons.pt"
DEFAULT_DATASET_DIR = ROOT_DIR / "datasets" / "firearms"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def count_images_and_labels(dataset_dir: Path, split: str) -> Tuple[int, int]:
    img_dir = dataset_dir / "images" / split
    lbl_dir = dataset_dir / "labels" / split
    images = (
        [p for p in img_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS]
        if img_dir.is_dir()
        else []
    )
    labels = list(lbl_dir.rglob("*.txt")) if lbl_dir.is_dir() else []
    return len(images), len(labels)


def validate_dataset(dataset_dir: Path, data_yaml: Path) -> Tuple[bool, str]:
    if not data_yaml.is_file():
        return False, f"Dataset config not found: {data_yaml}"
    if not dataset_dir.is_dir():
        return (
            False,
            f"Firearm dataset directory not found: {dataset_dir}\n"
            "Expected YOLO layout:\n"
            "  datasets/firearms/images/train/\n"
            "  datasets/firearms/images/val/\n"
            "  datasets/firearms/labels/train/\n"
            "  datasets/firearms/labels/val/",
        )

    train_imgs, train_lbls = count_images_and_labels(dataset_dir, "train")
    val_imgs, val_lbls = count_images_and_labels(dataset_dir, "val")

    if train_imgs == 0 or train_lbls == 0:
        return (
            False,
            f"Training split is empty or unlabeled (images={train_imgs}, labels={train_lbls}). "
            "Populate datasets/firearms/images/train and datasets/firearms/labels/train first.",
        )
    if val_imgs == 0 or val_lbls == 0:
        return (
            False,
            f"Validation split is empty or unlabeled (images={val_imgs}, labels={val_lbls}). "
            "Populate datasets/firearms/images/val and datasets/firearms/labels/val first.",
        )
    return True, f"Dataset valid (train: {train_imgs} imgs / {train_lbls} lbls, val: {val_imgs} imgs / {val_lbls} lbls)."


def select_device(requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        import torch
        return "0" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train YOLOv8 firearm/weapon detector for TRINETRA AI")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_YAML, help="Path to dataset.yaml")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR, help="Path to YOLO dataset root")
    parser.add_argument("--base-model", type=Path, default=DEFAULT_BASE_MODEL, help="Base pretrained YOLO weights")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_MODEL, help="Destination path for best.pt")
    parser.add_argument("--epochs", type=int, default=50, help="Number of training epochs")
    parser.add_argument("--imgsz", type=int, default=640, help="Training image size")
    parser.add_argument("--batch", type=int, default=16, help="Batch size (use 4-8 on CPU or low VRAM)")
    parser.add_argument("--device", type=str, default="auto", help="'auto', 'cpu', or GPU index e.g. '0'")
    parser.add_argument("--patience", type=int, default=15, help="Early stopping patience")
    parser.add_argument("--check-only", action="store_true", help="Validate dataset & environment without training")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    ok, msg = validate_dataset(args.dataset_dir, args.data)
    print(f"[Dataset Check] {msg}")
    if not ok:
        print(
            "\nRefusing to train or generate fake weights without real labeled data.\n"
            "See ai_engine/models/firearms/README.md for dataset & pretrained-weight setup."
        )
        return 1

    if not args.base_model.is_file():
        print(f"[Model Check] Base model not found: {args.base_model}")
        return 1

    device = select_device(args.device)
    print(f"[Config] base={args.base_model.name} | device={device} | epochs={args.epochs} | imgsz={args.imgsz} | batch={args.batch}")

    if args.check_only:
        print("[Check Complete] Ready to train.")
        return 0

    from ultralytics import YOLO

    project_dir = HERE / "runs"
    run_name = "firearm_yolov8s"
    model = YOLO(str(args.base_model))

    results = model.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=device,
        patience=args.patience,
        project=str(project_dir),
        name=run_name,
        exist_ok=True,
    )

    best_pt = project_dir / run_name / "weights" / "best.pt"
    if not best_pt.is_file():
        print(f"[Error] Expected trained checkpoint missing: {best_pt}")
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best_pt, args.output)
    print(f"\n[Exported] Trained firearm detector saved to: {args.output}")

    # Evaluate exported checkpoint on validation split
    metrics = model.val(data=str(args.data), imgsz=args.imgsz, device=device)
    try:
        print(
            f"[Metrics] mAP50={metrics.box.map50:.4f} | mAP50-95={metrics.box.map:.4f} "
            f"| Precision={metrics.box.mp:.4f} | Recall={metrics.box.mr:.4f}"
        )
    except Exception:
        print(f"[Metrics] Validation complete: {results}")

    print("\nEnable in .env:")
    print("  WEAPON_MODEL_PATH=ai_engine/models/weapons.pt")
    print("  WEAPON_CONFIDENCE_THRESHOLD=0.55")
    return 0


if __name__ == "__main__":
    sys.exit(main())
