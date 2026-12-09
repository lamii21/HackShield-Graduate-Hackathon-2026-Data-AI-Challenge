"""Time-boxed YOLO fine-tuning on VehiDE, then evaluation on the held-out test split.

Requires the optional vision dependencies (``requirements-vision.txt``) and a dataset
prepared by ``python -m vericlaim.vision.vehide``. Nothing in this module runs during
the tests or the demo; ``ultralytics`` and ``torch`` are imported lazily.

Usage:
    python -m vericlaim.vision.train_yolo [--hours 2] [--model yolo11s.pt] [--fraction 1.0]
    python -m vericlaim.vision.train_yolo --skip-train   # re-evaluate models/vehide-yolo.pt

Outputs:
    models/vehide-yolo.pt                 best weights (gitignored)
    models/runs/<name>/                   ultralytics run folders (gitignored)
    results/vision/vehide_metrics.json    held-out test metrics, overall and per class
    results/vision/*.png                  confusion matrix and PR curve of the test split
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import shutil
import time
from pathlib import Path
from typing import Any

from .. import config

logger = logging.getLogger(__name__)

RUNS_DIR = config.MODELS_DIR / "runs"
PLOTS_TO_KEEP = ("confusion_matrix_normalized.png", "BoxPR_curve.png", "PR_curve.png")


def summarize_metrics(metrics: Any) -> dict[str, Any]:
    """Overall and per-class detection metrics from an ultralytics ``DetMetrics`` object.

    Args:
        metrics: Result of ``YOLO.val()``; uses ``box``, ``ap_class_index`` and ``names``.

    Returns:
        mAP50, mAP50-95, mean precision and recall, and per-class mAP50 / mAP50-95.
    """
    box, names = metrics.box, metrics.names
    per_class = {
        names[int(cls)]: {"map50": round(float(box.ap50[i]), 4), "map50_95": round(float(box.ap[i]), 4)}
        for i, cls in enumerate(metrics.ap_class_index)
    }
    return {
        "map50": round(float(box.map50), 4),
        "map50_95": round(float(box.map), 4),
        "precision": round(float(box.mp), 4),
        "recall": round(float(box.mr), 4),
        "per_class": per_class,
    }


def hardware_info() -> dict[str, Any]:
    """Versions and GPU used, recorded next to the metrics for reproducibility."""
    import torch
    import ultralytics

    return {
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "cuda": torch.version.cuda,
        "torch": torch.__version__,
        "ultralytics": ultralytics.__version__,
        "python": platform.python_version(),
        "os": platform.platform(),
    }


def train(args: argparse.Namespace) -> tuple[Path, float]:
    """Fine-tune the base model, stopping after ``args.hours`` hours at most.

    Returns:
        Path of the best weights (selected on the val split) and training time in seconds.
    """
    from ultralytics import YOLO

    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(config.MODELS_DIR / args.model))  # base weights are downloaded into models/
    start = time.perf_counter()
    model.train(
        data=str(args.data),
        time=args.hours,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        patience=args.patience,
        workers=args.workers,
        fraction=args.fraction,
        seed=args.seed,
        deterministic=True,
        project=str(RUNS_DIR),
        name=args.name,
        exist_ok=True,
        plots=True,
    )
    return Path(model.trainer.best), time.perf_counter() - start


def evaluate(weights: Path, args: argparse.Namespace) -> tuple[dict[str, Any], Path]:
    """Evaluate weights on the held-out test split (official VehiDE val annotations).

    Returns:
        The metrics summary (with per-stage inference speed) and the run folder.
    """
    from ultralytics import YOLO

    metrics = YOLO(str(weights)).val(
        data=str(args.data),
        split="test",
        imgsz=args.imgsz,
        batch=args.batch,
        project=str(RUNS_DIR),
        name=f"{args.name}-test",
        exist_ok=True,
        plots=True,
    )
    summary = summarize_metrics(metrics)
    summary["speed_ms_per_image"] = {k: round(float(v), 2) for k, v in metrics.speed.items()}
    return summary, Path(metrics.save_dir)


def parse_args() -> argparse.Namespace:
    """Command line options; defaults come from ``config``."""
    p = argparse.ArgumentParser(description="Time-boxed YOLO training on VehiDE")
    p.add_argument("--data", type=Path, default=config.VEHIDE_YOLO_DIR / "dataset.yaml")
    p.add_argument("--model", default=config.YOLO_BASE_MODEL, help="base weights, e.g. yolo11s.pt")
    p.add_argument(
        "--hours", type=float, default=config.YOLO_TRAIN_HOURS, help="time budget (wins over epochs)"
    )
    p.add_argument("--epochs", type=int, default=config.YOLO_MAX_EPOCHS)
    p.add_argument("--imgsz", type=int, default=config.YOLO_IMGSZ)
    p.add_argument("--batch", type=int, default=config.YOLO_BATCH)
    p.add_argument("--patience", type=int, default=config.YOLO_PATIENCE)
    p.add_argument("--workers", type=int, default=config.YOLO_WORKERS)
    p.add_argument("--fraction", type=float, default=1.0, help="share of train images (smoke runs)")
    p.add_argument("--seed", type=int, default=config.SEED)
    p.add_argument("--name", default=None, help="run name (default: vehide-<model>)")
    p.add_argument("--skip-train", action="store_true", help="only evaluate the existing weights")
    args = p.parse_args()
    args.name = args.name or f"vehide-{Path(args.model).stem}"
    return args


def main() -> None:
    """Train (unless --skip-train), evaluate on the test split and write the metrics file."""
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not args.data.is_file():
        raise SystemExit(f"{args.data} not found: run `python -m vericlaim.vision.vehide` first.")

    train_seconds = None
    if args.skip_train:
        weights = config.YOLO_WEIGHTS
    else:
        best, train_seconds = train(args)
        config.YOLO_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(best, config.YOLO_WEIGHTS)
        weights = config.YOLO_WEIGHTS
        logger.info("Best weights copied to %s", weights)

    test_metrics, test_dir = evaluate(weights, args)
    config.VISION_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for plot in PLOTS_TO_KEEP:
        if (test_dir / plot).is_file():
            shutil.copy2(test_dir / plot, config.VISION_RESULTS_DIR / f"vehide_test_{plot}")

    settings = {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()}
    settings["data"] = Path(settings["data"]).name  # no local absolute paths in committed results
    report = {
        "split": "test (official VehiDE val annotations, never used for training or selection)",
        "settings": settings,
        "train_time_s": round(train_seconds, 1) if train_seconds is not None else None,
        "model_size_mb": round(weights.stat().st_size / 1e6, 2),
        "hardware": hardware_info(),
        "test": test_metrics,
    }
    out = config.VISION_RESULTS_DIR / "vehide_metrics.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Test mAP50=%.3f mAP50-95=%.3f -> %s", test_metrics["map50"], test_metrics["map50_95"], out)


if __name__ == "__main__":
    main()
