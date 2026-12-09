"""Image agent: detects vehicle damage on claim photos.

Backends (selected by ``VERICLAIM_IMAGE_BACKEND``):
- ``heuristic``: colour-anomaly baseline, works without any download (default, used by the tests);
- ``onnx``: detector fine-tuned on VehiDE (``notebooks/vehide_train_kaggle.ipynb``), exported to
  ONNX and run with onnxruntime + numpy, no torch needed;
- ``yolo``: the same detector as ultralytics ``.pt`` weights (optional ``ultralytics`` install).
A selected model whose file is missing falls back to ``heuristic``, with a warning.

Important: SVG ``<title>``, ``<desc>`` and ``<text>`` elements are NEVER model input.
They are removed before rasterisation (:func:`strip_svg_text`), so neither their
words nor the rendered caption pixels reach a detector. They are only used as ground
truth to evaluate this agent (see eval/).
"""

from __future__ import annotations

import functools
import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import config, history
from ..schemas import AgentResult, Attachment, ClaimFile, ErrorState, Evidence, PipelineError
from .ids import unique_slugs

logger = logging.getLogger(__name__)


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 normalised to [0, 1]
    area_ratio: float


SVG_TEXT_TAGS = {"title", "desc", "text"}
ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def strip_svg_text(data: bytes) -> bytes:
    """Remove every ``<title>``, ``<desc>`` and ``<text>`` element from an SVG document.

    Args:
        data: Raw SVG bytes.

    Returns:
        The SVG without any text element, serialised again.

    Raises:
        xml.etree.ElementTree.ParseError: If the file is not well-formed XML.
    """
    root = ET.fromstring(data)
    for parent in list(root.iter()):
        for child in list(parent):
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] in SVG_TEXT_TAGS:
                parent.remove(child)
    return ET.tostring(root)


def load_rgb(path: Path) -> np.ndarray:
    """Load any supported image as an HxWx3 uint8 array.

    SVG files are stripped of their text elements, then rasterised with PyMuPDF. Raster files are
    turned upright with their EXIF orientation tag first, the frame the VehiDE model was trained in
    (a phone photo stored sideways would otherwise reach the detector lying on its side).
    """
    if path.suffix.lower() == ".svg":
        import pymupdf

        svg = strip_svg_text(path.read_bytes())
        pix = pymupdf.open(stream=svg, filetype="svg")[0].get_pixmap()
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        return arr[:, :, :3].copy()
    from PIL import Image, ImageOps

    with Image.open(path) as img:
        return np.asarray(ImageOps.exif_transpose(img).convert("RGB"))


class HeuristicDetector:
    """Baseline: flags saturated red regions (damage markers / exposed paint / rust).

    Deliberately simple and transparent. It is the reference the VehiDE model must beat.
    """

    name = "heuristic-colour-v1"

    def detect(self, img: np.ndarray) -> list[Detection]:
        rgb = img.astype(int)
        r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        mask = (r > 150) & (r - g > 60) & (r - b > 60)
        ratio = float(mask.mean())
        if ratio < 0.002:
            return []
        ys, xs = np.where(mask)
        h, w = mask.shape
        bbox = (xs.min() / w, ys.min() / h, xs.max() / w, ys.max() / h)
        # Fixed value, not a measured probability: the heuristic has no calibration data (model card).
        return [Detection(label="damage", confidence=0.75, bbox=bbox, area_ratio=ratio)]


class YoloDetector:
    """VehiDE-trained detector. Requires `ultralytics` and the weights file."""

    name = "yolo-vehide"

    def __init__(self, weights: Path = config.YOLO_WEIGHTS):
        from ultralytics import YOLO  # optional dependency

        self.model = YOLO(str(weights))

    def detect(self, img: np.ndarray) -> list[Detection]:
        res = self.model.predict(img, verbose=False)[0]
        h, w = img.shape[:2]
        out = []
        for box, conf, cls in zip(
            res.boxes.xyxy.tolist(), res.boxes.conf.tolist(), res.boxes.cls.tolist(), strict=True
        ):
            x0, y0, x1, y1 = box
            out.append(
                Detection(
                    label=res.names[int(cls)],
                    confidence=float(conf),
                    bbox=(x0 / w, y0 / h, x1 / w, y1 / h),
                    area_ratio=(x1 - x0) * (y1 - y0) / (w * h),
                )
            )
        return out


class OnnxDetector:
    """VehiDE-trained detector exported to ONNX (onnxruntime + numpy, no torch)."""

    name = "yolo-vehide-onnx"

    def __init__(self, path: Path = config.YOLO_ONNX):
        from ..vision.onnx_yolo import OnnxYolo

        self.model = OnnxYolo(path, conf=config.YOLO_CONF, iou=config.YOLO_IOU, max_det=config.YOLO_MAX_DET)

    def detect(self, img: np.ndarray) -> list[Detection]:
        boxes, scores, classes = self.model.predict(img)
        h, w = img.shape[:2]
        return [
            Detection(
                label=self.model.names[int(c)],
                confidence=float(s),
                bbox=(float(x0) / w, float(y0) / h, float(x1) / w, float(y1) / h),
                area_ratio=float((x1 - x0) * (y1 - y0)) / (w * h),
            )
            for (x0, y0, x1, y1), s, c in zip(boxes, scores, classes, strict=True)
        ]


@functools.lru_cache(maxsize=4)
def _onnx_detector(path: Path) -> OnnxDetector:
    """One ONNX session per model file, reused across claims."""
    return OnnxDetector(path)


def get_detector():
    """The detector selected by ``config.IMAGE_BACKEND``, or the heuristic if its model file is missing."""
    backend = config.IMAGE_BACKEND
    if backend == "onnx":
        if config.YOLO_ONNX.is_file():
            return _onnx_detector(config.YOLO_ONNX)
        logger.warning("ONNX model %s not found: using the heuristic image backend", config.YOLO_ONNX.name)
    elif backend == "yolo":
        if config.YOLO_WEIGHTS.is_file():
            return YoloDetector()
        logger.warning(
            "YOLO weights %s not found: using the heuristic image backend", config.YOLO_WEIGHTS.name
        )
    elif backend != "heuristic":
        logger.warning("Unknown image backend %r: using the heuristic image backend", backend)
    return HeuristicDetector()


def severity_from(detections: list[Detection]) -> str:
    total = sum(d.area_ratio for d in detections)
    if total == 0:
        return "none"
    if total < 0.005:
        return "minor"
    if total < 0.06:
        return "moderate"
    return "severe"


def _analyse(att: Attachment, img_slug: str, detector) -> AgentResult:
    res = AgentResult(agent="image_agent")
    try:
        img = load_rgb(att.path)
    except Exception as exc:
        res.errors.append(
            PipelineError(
                stage="image_agent",
                state=ErrorState.LOW_QUALITY,
                message=f"Image unreadable: {type(exc).__name__}",
                source_ref=att.ref,
            )
        )
        return res
    h, w = img.shape[:2]
    if min(h, w) < config.MIN_IMAGE_SIDE_PX or float(img.std()) < 2.0:
        res.errors.append(
            PipelineError(
                stage="image_agent",
                state=ErrorState.LOW_QUALITY,
                message=f"Image too small or blank ({w}x{h}).",
                source_ref=att.ref,
            )
        )
        return res

    dets = detector.detect(img)
    fingerprint = history.pixel_sha(img)
    photo_hash = history.dhash(img)
    sev = severity_from(dets)
    damaged = bool(dets)
    conf = max((d.confidence for d in dets), default=0.8)
    claim = (
        f"L'image montre un dommage de gravite '{sev}' ({len(dets)} zone(s) detectee(s))."
        if damaged
        else "L'image ne montre pas de dommage detectable."
    )
    res.evidences.append(
        Evidence(
            evidence_id=f"ev-image-{img_slug}",
            source_type="image",
            source_ref=att.ref,
            claim=claim,
            confidence=round(conf, 2),
            attributes={
                "field": "damage",
                "damage_detected": damaged,
                "severity": sev,
                "detections": [
                    {
                        "label": d.label,
                        "confidence": round(d.confidence, 3),
                        "bbox": [round(x, 3) for x in d.bbox],
                        "area_ratio": round(d.area_ratio, 4),
                    }
                    for d in dets
                ],
                "backend": detector.name,
                "pixel_sha": fingerprint,
                "dhash": photo_hash,
                # Declared with the claim (optional), never inferred from pixels or file names.
                "declared_view": att.view,
            },
        )
    )
    return res


def run(claim: ClaimFile) -> AgentResult:
    """Analyse every image attachment of the claim.

    Args:
        claim: The normalised claim.

    Returns:
        One ``damage`` evidence per usable image, quality errors, images read and backend.
    """
    detector = get_detector()
    images = [a for a in claim.attachments if a.kind == "image" and a.exists]
    refs = [a.ref for a in images] + (["history:image-index"] if images else [])
    out = AgentResult(agent="image_agent", input_refs=refs, backend=detector.name)
    for att, img_slug in zip(images, unique_slugs([a.path for a in images]), strict=True):
        r = _analyse(att, img_slug, detector)
        out.evidences += r.evidences
        out.errors += r.errors
    out.evidences += [d for ev in list(out.evidences) if (d := duplicate_evidence(ev, claim)) is not None]
    return out


def duplicate_evidence(photo: Evidence, claim: ClaimFile) -> Evidence | None:
    """Evidence that the exact same photo was already sent with an earlier claim, if any."""
    matches = history.earlier_reuse(photo.attributes["pixel_sha"], claim.claim_id, claim.incident.date)
    if not matches:
        return None
    match = matches[0]
    return Evidence(
        evidence_id=f"{photo.evidence_id}-history",
        source_type="image",
        source_ref=f"history:{match.claim_id}/{match.ref}",
        claim=f"La photo {photo.source_ref} (empreinte {photo.attributes['pixel_sha']}) est identique a une "
        f"photo du dossier {match.claim_id} du {match.incident_date.isoformat()}.",
        confidence=1.0,
        attributes={
            "field": "image_duplicate",
            "pixel_sha": photo.attributes["pixel_sha"],
            "photo_evidence_id": photo.evidence_id,
            "matched_claim_id": match.claim_id,
            "matched_ref": match.ref,
            "matched_incident_date": match.incident_date.isoformat(),
        },
    )
