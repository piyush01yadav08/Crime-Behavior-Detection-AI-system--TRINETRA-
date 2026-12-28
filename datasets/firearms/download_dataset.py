"""
Helper script to download public firearm/weapon detection datasets into `datasets/firearms/`.
Run from your normal terminal with internet access (never creates fake/dummy data).

Examples:
    # Clone University of Granada OD-WeaponDetection (CC BY-SA 4.0)
    python datasets/firearms/download_dataset.py --source ugr

    # Download a Kaggle YOLO dataset (requires `pip install kaggle` & ~/.kaggle/kaggle.json)
    python datasets/firearms/download_dataset.py --source kaggle --slug mohamedgamal0/gun-dataset-yolo-v8

    # Download & extract a direct ZIP URL (e.g. Roboflow YOLOv8 export link)
    python datasets/firearms/download_dataset.py --source url --url "<DIRECT_ZIP_URL>"
"""
import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

DEST_DIR = Path(__file__).resolve().parent


def ensure_layout():
    for sub in ("images/train", "images/val", "labels/train", "labels/val"):
        (DEST_DIR / sub).mkdir(parents=True, exist_ok=True)


def download_ugr():
    target = DEST_DIR / "OD-WeaponDetection"
    if target.exists():
        print(f"[Info] Already exists: {target}")
        return 0
    if not shutil.which("git"):
        print("[Error] 'git' is not installed or not on PATH. Download manually from:")
        print("  https://github.com/ari-dasci/OD-WeaponDetection")
        return 1
    print("[Downloading] Cloning ari-dasci/OD-WeaponDetection ...")
    res = subprocess.run(
        ["git", "clone", "--depth", "1", "https://github.com/ari-dasci/OD-WeaponDetection.git", str(target)],
        check=False,
    )
    if res.returncode != 0:
        print("[Error] git clone failed. Check your internet connection or download the ZIP from GitHub.")
        return res.returncode
    print(f"[Done] Saved to: {target}")
    return 0


def download_kaggle(slug: str):
    if not slug:
        print("[Error] Provide --slug owner/dataset-name")
        return 1
    kaggle_cmd = None
    if shutil.which("kaggle"):
        kaggle_cmd = ["kaggle"]
    else:
        try:
            import kaggle  # noqa: F401
            kaggle_cmd = [sys.executable, "-m", "kaggle"]
        except ImportError:
            print("[Error] Kaggle CLI not installed. Run: pip install kaggle")
            print("Then place your API token at ~/.kaggle/kaggle.json")
            return 1
    raw_dir = DEST_DIR / "raw_kaggle"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cmd = kaggle_cmd + ["datasets", "download", "-d", slug, "--unzip", "-p", str(raw_dir)]
    print(f"[Downloading] {' '.join(cmd)}")
    res = subprocess.run(cmd, check=False)
    if res.returncode != 0:
        print("[Error] Kaggle download failed. Check your API token and dataset slug.")
        return res.returncode
    print(f"[Done] Extracted to: {raw_dir}")
    print("[Next] Move/map train & val folders into datasets/firearms/{images,labels}/{train,val}/")
    return 0


def download_zip_url(url: str):
    if not url:
        print("[Error] Provide --url <direct-zip-url>")
        return 1
    zip_path = DEST_DIR / "dataset_download.zip"
    extract_dir = DEST_DIR / "raw_zip"
    extract_dir.mkdir(parents=True, exist_ok=True)
    print(f"[Downloading] {url}")
    try:
        urllib.request.urlretrieve(url, str(zip_path))
    except Exception as exc:
        print(f"[Error] Download failed: {exc}")
        return 1
    print(f"[Extracting] {zip_path} -> {extract_dir}")
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)
    finally:
        zip_path.unlink(missing_ok=True)
    print(f"[Done] Extracted to: {extract_dir}")
    print("[Next] Move/map train & val folders into datasets/firearms/{images,labels}/{train,val}/")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Download public firearm datasets into datasets/firearms/")
    parser.add_argument("--source", choices=["ugr", "kaggle", "url"], required=True)
    parser.add_argument("--slug", default="", help="Kaggle dataset slug (owner/dataset)")
    parser.add_argument("--url", default="", help="Direct ZIP URL (e.g. Roboflow export link)")
    args = parser.parse_args()

    ensure_layout()
    if args.source == "ugr":
        return download_ugr()
    if args.source == "kaggle":
        return download_kaggle(args.slug)
    return download_zip_url(args.url)


if __name__ == "__main__":
    sys.exit(main())
