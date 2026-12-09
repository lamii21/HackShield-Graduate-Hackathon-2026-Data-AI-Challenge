"""Demo on real photos: VehiDE test images through the whole pipeline.

The Kaggle/Colab notebook keeps 20 VehiDE test images (``models/vehide-samples/images``,
with their YOLO ground-truth boxes in ``labels/``). They are local only: VehiDE images are
never committed. This module builds one demo claim per image, a copy of official case
``CLM-SYN-001`` whose photo is replaced by the real one (same form, policy and
estimate), and runs the pipeline with the selected image backend.

It shows what the trained detector sees on real photos, next to the ground truth, and
how the decision reacts. It is a demonstration, not a measurement: the detector's
measured scores are in ``results/vision/vehide_metrics.json``, and the estimate of case
001 was not written for these vehicles, so a severity mismatch is expected on some of
them. No rule is tuned from this output.

Usage: ``python -m vericlaim.eval.real_photos`` writes ``results/vision/real-photo-demo.json``
(file names and numbers only, no image).
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .. import config, intake

log = logging.getLogger(__name__)

SAMPLES_DIR = config.MODELS_DIR / "vehide-samples"
BASE_CLAIM = "CLM-SYN-001"
OUT = config.VISION_RESULTS_DIR / "real-photo-demo.json"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@contextmanager
def image_backend(backend: str) -> Iterator[str]:
    """Run a block with ``config.IMAGE_BACKEND`` set to ``backend``, then restore the previous value.

    The backend is a process-wide setting: the real-photo cases (demo, app) use this switch so the
    official cases, the bench and the tests keep the default backend.

    Args:
        backend: ``heuristic``, ``onnx`` or ``yolo``.

    Yields:
        Name of the detector actually used (the heuristic when the model file is missing).
    """
    from ..agents import image_agent

    previous = config.IMAGE_BACKEND
    config.IMAGE_BACKEND = backend
    try:
        yield image_agent.get_detector().name
    finally:
        config.IMAGE_BACKEND = previous


def list_samples(samples_dir: Path = SAMPLES_DIR) -> list[Path]:
    """The real sample images, sorted (empty if the Kaggle outputs were not imported)."""
    images = samples_dir / "images"
    if not images.is_dir():
        return []
    return sorted(p for p in images.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


def ground_truth(image: Path, class_names: list[str] | None = None) -> list[str]:
    """Class of every ground-truth box of a sample (YOLO label file next to ``images/``)."""
    label = image.parent.parent / "labels" / f"{image.stem}.txt"
    if not label.is_file():
        return []
    out = []
    for line in label.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cid = int(line.split()[0])
            out.append(class_names[cid] if class_names and cid < len(class_names) else str(cid))
    return out


def class_names(metrics_file: Path) -> list[str] | None:
    """Detector class names recorded by the training notebook (``onnx.classes`` in its metrics).

    Args:
        metrics_file: ``results/vision/vehide_metrics.json``.

    Returns:
        Class names indexed by class id, or None when the file or the list is missing.
    """
    if not metrics_file.is_file():
        return None
    metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
    return metrics.get("classes") or (metrics.get("onnx") or {}).get("classes")


def demo_claims(
    samples: list[Path], base_claim: str = BASE_CLAIM, claims: dict[str, dict[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    """One raw claim per real photo: the base claim with its image attachments replaced.

    Args:
        samples: Real images (``list_samples``).
        base_claim: Official claim copied for the form, policy and estimate.
        claims: Raw claims to copy from (defaults to the official synthetic dataset).

    Returns:
        Raw records keyed by ``CLM-REAL-01``, ``CLM-REAL-02``..., ready for ``pipeline.process``.
    """
    claims = claims if claims is not None else intake.load_synthetic_claims()
    base = claims[base_claim]
    base_dir = Path(base["_base_dir"])
    keep = [a for a in base.get("attachments", []) if intake._kind_for(base_dir / _ref(a)) != "image"]
    out = {}
    for i, image in enumerate(samples, start=1):
        rec = copy.deepcopy(base)
        rec["claim_id"] = f"CLM-REAL-{i:02d}"
        rec["attachments"] = [*keep, str(image.resolve())]
        rec["_real_photo"] = image.name
        out[rec["claim_id"]] = rec
    return out


def _ref(attachment: str | dict[str, Any]) -> str:
    return attachment if isinstance(attachment, str) else attachment.get("path", "")


def run(samples_dir: Path = SAMPLES_DIR, backend: str = "onnx", out: Path = OUT) -> dict[str, Any]:
    """Run the pipeline on every real photo and write the demo report.

    Args:
        samples_dir: Imported notebook samples.
        backend: Image backend for this run (``onnx`` by default; falls back to the heuristic,
            and says so, if the model file is missing).
        out: Output JSON.

    Raises:
        FileNotFoundError: If no sample image is available.
    """
    from .. import pipeline

    samples = list_samples(samples_dir)
    if not samples:
        raise FileNotFoundError(f"no image in {samples_dir / 'images'}: import the Kaggle outputs first")
    classes = class_names(config.VISION_RESULTS_DIR / "vehide_metrics.json")

    with image_backend(backend) as used:
        rows = []
        for cid, raw in demo_claims(samples).items():
            result = pipeline.process(raw)
            store, decision = result["evidence_store"], result["decision"]
            image_ev = next(iter(store.find("damage", "image")), None) if store else None
            attrs = image_ev.attributes if image_ev else {}
            truth = ground_truth(samples_dir / "images" / raw["_real_photo"], classes)
            rows.append(
                {
                    "claim_id": cid,
                    "image": raw["_real_photo"],
                    "truth_boxes": len(truth),
                    "truth_classes": sorted(set(truth)),
                    "damage_detected": attrs.get("damage_detected"),
                    "severity": attrs.get("severity"),
                    "detections": len(attrs.get("detections") or []),
                    "detected_classes": sorted({d.get("label", "") for d in attrs.get("detections") or []}),
                    "decision": decision.decision,
                    "route": decision.route,
                    "rule": decision.rule,
                    "fraud_signals": [s.code for s in store.fraud.details] if store and store.fraud else [],
                }
            )

    damaged = [r for r in rows if r["truth_boxes"]]
    report = {
        "base_claim": BASE_CLAIM,
        "backend_requested": backend,
        "backend_used": used,
        "fell_back_to_heuristic": backend != "heuristic" and used.startswith("heuristic"),
        "n": len(rows),
        "damaged_in_truth": len(damaged),
        "damage_found_on_damaged": sum(bool(r["damage_detected"]) for r in damaged),
        "routes": {
            k: sum(r["route"] == k for r in rows) for k in ("automatic", "human_review", "fraud_review")
        },
        "note": "Demonstration on 20 VehiDE test images, not a measurement (see vehide_metrics.json).",
        "cases": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Demo of the pipeline on real VehiDE photos.")
    parser.add_argument("--backend", default="onnx", choices=["onnx", "heuristic", "yolo"])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    report = run(backend=args.backend)
    log.info(
        "%d real photos, backend %s: damage found on %d of %d damaged; routes %s",
        report["n"],
        report["backend_used"],
        report["damage_found_on_damaged"],
        report["damaged_in_truth"],
        report["routes"],
    )
    log.info("Wrote %s", OUT.relative_to(config.ROOT).as_posix())


if __name__ == "__main__":
    main()
