"""What changes when the image agent runs the VehiDE model instead of the default detector.

The bench, the tests and the deployed app run the default ``heuristic`` backend. This module
measures the ``onnx`` backend (``models/vehide-yolo.onnx``) next to it, without changing the default:

- the four official cases: decision, route, citations, risk and rule under each backend;
- the dev split: the bench metrics under each backend;
- the real VehiDE photos of ``models/vehide-samples``: damage found under each backend
  (the gap between real photos and SVG illustrations, in both directions);
- the CPU latency of the ONNX model on this machine.

Output: ``results/vision/onnx-backend.json``.

Usage:
    python -m vericlaim.eval.onnx_backend [--skip-dev]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import platform
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np

from .. import config
from .real_photos import image_backend

logger = logging.getLogger(__name__)
OUT = config.VISION_RESULTS_DIR / "onnx-backend.json"
BACKENDS = ("heuristic", "onnx")
COMPARED = ("decision", "route", "citations", "risk", "rule")
DEV_KEYS = (
    "n",
    "outcome_accuracy",
    "route_accuracy",
    "automatic_precision",
    "human_review_rate",
    "fraud_score_auc",
)


def official_cases() -> dict[str, Any]:
    """Run the official cases (without the ``CLM-DEMO-001`` copy) under each backend.

    Returns:
        Per backend, the detector used and per case the decision fields and image evidence;
        per case, the list of fields that differ between the two backends.
    """
    from .. import intake, pipeline

    claims = {k: v for k, v in sorted(intake.load_synthetic_claims().items()) if k != "CLM-DEMO-001"}
    out: dict[str, Any] = {"backends": {}, "changed": {}}
    for backend in BACKENDS:
        with image_backend(backend) as used:
            cases = {}
            for cid, raw in claims.items():
                result = pipeline.process(raw)
                decision, store = result["decision"], result["evidence_store"]
                cases[cid] = {
                    "decision": decision.decision,
                    "route": decision.route,
                    "citations": sorted(decision.citations),
                    "risk": decision.fraud_risk,
                    "rule": decision.rule,
                    "images": [
                        {
                            "evidence_id": e.evidence_id,
                            "damage_detected": e.attributes.get("damage_detected"),
                            "severity": e.attributes.get("severity"),
                        }
                        for e in (store.find("damage", "image") if store else [])
                    ],
                }
        out["backends"][backend] = {"detector": used, "cases": cases}
    base, other = (out["backends"][b]["cases"] for b in BACKENDS)
    for cid in base:
        out["changed"][cid] = [k for k in COMPARED if base[cid][k] != other[cid][k]]
    out["cases_changed"] = sum(bool(v) for v in out["changed"].values())
    out["decision_route_or_citation_changed"] = any(
        k in ("decision", "route", "citations") for v in out["changed"].values() for k in v
    )
    return out


def dev_split(split_dir: Path = config.GENERATED_DIR / "dev") -> dict[str, Any]:
    """Bench metrics of the dev split under each backend (the test splits are not used here).

    Args:
        split_dir: Generated dev split (``make eval`` writes it).

    Returns:
        Per backend, the main bench metrics and the image-agent error counts.
    """
    from . import bench

    out: dict[str, Any] = {"split": "dev"}
    for backend in BACKENDS:
        with image_backend(backend) as used:
            m = bench.split_metrics(bench.evaluate_split(split_dir))
        out[backend] = {
            "detector": used,
            **{k: m.get(k) for k in DEV_KEYS},
            "image_agent_problem_rate": m["stage_problem_rate"].get("image_agent"),
            "errors_first_at_image_agent": m["errors_by_stage"].get("image_agent", 0),
        }
    return out


def real_photos_summary(samples_dir: Path) -> dict[str, Any]:
    """Damage found on the real VehiDE photos under each backend.

    Args:
        samples_dir: ``models/vehide-samples``.

    Returns:
        Per backend, the detector used, photos with damage detected and routes.
    """
    from . import real_photos

    out: dict[str, Any] = {}
    for backend in BACKENDS:
        tmp = config.VISION_RESULTS_DIR / f".real-photo-{backend}.json"
        try:
            report = real_photos.run(samples_dir, backend=backend, out=tmp)
        finally:
            tmp.unlink(missing_ok=True)
        out[backend] = {
            k: report[k]
            for k in ("backend_used", "n", "damaged_in_truth", "damage_found_on_damaged", "routes")
        }
    return out


def local_latency(samples_dir: Path, repeats: int = 3, warmup: int = 3) -> dict[str, Any]:
    """CPU latency of the ONNX model on this machine.

    ``forward_ms`` times the model alone on a 640x640 input (comparable to the training notebook's
    figure); ``predict_ms`` adds letterbox, decoding and NMS on the real sample photos.

    Args:
        samples_dir: ``models/vehide-samples`` (its ``images/`` are used).
        repeats: Passes over the sample images.
        warmup: Untimed runs before measuring.

    Returns:
        Mean and p95 in milliseconds, and the machine description.
    """
    import onnxruntime as ort

    from ..agents.image_agent import load_rgb
    from ..vision.onnx_yolo import OnnxYolo

    model = OnnxYolo(
        config.YOLO_ONNX, conf=config.YOLO_CONF, iou=config.YOLO_IOU, max_det=config.YOLO_MAX_DET
    )
    images = [load_rgb(p) for p in sorted((samples_dir / "images").glob("*.jpg"))]
    blob = np.zeros((1, 3, model.imgsz, model.imgsz), dtype=np.float32)
    for _ in range(warmup):
        model.session.run(None, {model.input_name: blob})
        model.predict(images[0])

    def timed(fn, *args) -> float:
        t0 = time.perf_counter()
        fn(*args)
        return 1000 * (time.perf_counter() - t0)

    forward = [timed(model.session.run, None, {model.input_name: blob}) for _ in range(repeats * len(images))]
    predict = [timed(model.predict, img) for _ in range(repeats) for img in images]

    def summary(values: list[float]) -> dict[str, float]:
        return {
            "mean_ms": round(statistics.fmean(values), 1),
            "p95_ms": round(float(np.percentile(values, 95)), 1),
            "runs": len(values),
        }

    return {
        "forward_ms": summary(forward),
        "predict_ms": summary(predict),
        "machine": {
            "processor": platform.processor() or platform.machine(),
            "system": f"{platform.system()} {platform.release()}",
            "python": platform.python_version(),
            "onnxruntime": ort.__version__,
            "threads": "onnxruntime default",
        },
    }


def run(samples_dir: Path | None = None, out: Path = OUT, skip_dev: bool = False) -> dict[str, Any]:
    """Measure the onnx backend next to the default one and write ``out``.

    Args:
        samples_dir: Real sample photos (default ``models/vehide-samples``).
        out: Output JSON.
        skip_dev: Do not run the dev split (about two minutes per backend).

    Returns:
        The report written.

    Raises:
        FileNotFoundError: If the ONNX model is missing.
    """
    if not config.YOLO_ONNX.is_file():
        raise FileNotFoundError(f"{config.YOLO_ONNX} not found: import the Kaggle outputs first")
    samples_dir = samples_dir or config.MODELS_DIR / "vehide-samples"
    report: dict[str, Any] = {
        "default_backend": config.IMAGE_BACKEND,
        "model_sha256": hashlib.sha256(config.YOLO_ONNX.read_bytes()).hexdigest(),
        "official_cases": official_cases(),
        "real_photos": real_photos_summary(samples_dir),
        "latency_local": local_latency(samples_dir),
    }
    if not skip_dev:
        report["dev"] = dev_split()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-dev", action="store_true", help="do not run the dev split")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logger.setLevel(logging.INFO)
    report = run(skip_dev=args.skip_dev)
    oc = report["official_cases"]
    logger.info("official cases changed under onnx: %s", {k: v for k, v in oc["changed"].items() if v})
    logger.info("local latency: %s", report["latency_local"]["forward_ms"])
    if "dev" in report:
        logger.info("dev: %s", {b: report["dev"][b]["outcome_accuracy"] for b in BACKENDS})
    logger.info("wrote %s", OUT.relative_to(config.ROOT))


if __name__ == "__main__":
    main()
