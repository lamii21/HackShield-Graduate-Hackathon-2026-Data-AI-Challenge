"""Place the outputs of notebooks/vehide_train_kaggle.ipynb into the repository layout.

Download the notebook's output from Kaggle (the ``vehide_outputs`` folder, or the whole output as
a ``.zip``), then run:

    python scripts/import_kaggle_outputs.py <folder-or-zip>

The model's SHA-256 is checked against ``metrics.json`` before anything is copied.

Destinations:
    best.onnx            -> models/vehide-yolo.onnx            (config.YOLO_ONNX)
    best.pt              -> models/vehide-yolo.pt              (config.YOLO_WEIGHTS, local only)
    samples/             -> models/vehide-samples/             (VehiDE images: local only)
    metrics.json         -> results/vision/vehide_metrics.json
    dataset_report.json  -> results/vision/vehide_dataset.json
    plots/*              -> results/vision/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vericlaim import config  # noqa: E402

logger = logging.getLogger("import_kaggle_outputs")
SAMPLES_DIR = config.MODELS_DIR / "vehide-samples"


def safe_extract(archive: Path, dest: Path) -> None:
    """Extract a zip, refusing absolute paths and ``..`` components."""
    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            parts = PurePosixPath(member.replace("\\", "/")).parts
            if member.startswith(("/", "\\")) or ".." in parts or (parts and ":" in parts[0]):
                raise SystemExit(f"Unsafe path in archive: {member!r}")
        zf.extractall(dest)


def find_outputs(root: Path) -> Path:
    """The folder holding ``metrics.json`` and ``best.onnx`` under ``root``."""
    for metrics in sorted(root.rglob("metrics.json")):
        if (metrics.parent / "best.onnx").is_file():
            return metrics.parent
    raise SystemExit(f"No folder with metrics.json and best.onnx under {root}")


def sha256(path: Path) -> str:
    """Hex SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def import_outputs(src: Path) -> dict[str, str]:
    """Verify and copy one Kaggle output folder; return what went where."""
    metrics = json.loads((src / "metrics.json").read_text(encoding="utf-8"))
    expected = metrics.get("onnx", {}).get("sha256")
    actual = sha256(src / "best.onnx")
    if expected != actual:
        raise SystemExit(f"best.onnx SHA-256 {actual} does not match metrics.json ({expected})")

    vision = config.VISION_RESULTS_DIR
    copies = {
        src / "best.onnx": config.YOLO_ONNX,
        src / "best.pt": config.YOLO_WEIGHTS,
        src / "metrics.json": vision / "vehide_metrics.json",
        src / "dataset_report.json": vision / "vehide_dataset.json",
    }
    copies.update({p: vision / p.name for p in sorted((src / "plots").glob("*")) if p.is_file()})
    done = {}
    for from_path, to_path in copies.items():
        if not from_path.is_file():
            logger.warning("Missing in the Kaggle output: %s", from_path.name)
            continue
        to_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(from_path, to_path)
        done[from_path.relative_to(src).as_posix()] = to_path.relative_to(config.ROOT).as_posix()
    if (src / "samples").is_dir():
        shutil.rmtree(SAMPLES_DIR, ignore_errors=True)
        shutil.copytree(src / "samples", SAMPLES_DIR)
        done["samples/"] = SAMPLES_DIR.relative_to(config.ROOT).as_posix() + "/"
    return done


def main() -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Import the VehiDE Kaggle notebook outputs")
    parser.add_argument("source", type=Path, help="downloaded output folder or .zip")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    with tempfile.TemporaryDirectory() as tmp:
        root = args.source
        if root.suffix.lower() == ".zip":
            safe_extract(root, Path(tmp))
            root = Path(tmp)
        done = import_outputs(find_outputs(root))
    for from_name, to_name in done.items():
        logger.info("%-40s -> %s", from_name, to_name)
    metrics = json.loads((config.VISION_RESULTS_DIR / "vehide_metrics.json").read_text(encoding="utf-8"))
    test = metrics["test"]
    logger.info(
        "Test split: mAP50=%.3f mAP50-95=%.3f; ONNX %.1f MB, SHA-256 verified",
        test["map50"],
        test["map50_95"],
        metrics["onnx"]["size_mb"],
    )
    logger.info("Enable it with VERICLAIM_IMAGE_BACKEND=onnx (in .env), then run the tests and `make eval`.")


if __name__ == "__main__":
    main()
