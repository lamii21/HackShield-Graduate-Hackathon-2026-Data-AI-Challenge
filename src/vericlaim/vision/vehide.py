"""Convert VehiDE annotations (VGG Image Annotator JSON) to the YOLO detection format.

VehiDE ships VIA JSON annotation files (an official train file and an official val
file) and image folders. This module:

1. finds the annotation files and indexes every image under the dataset root;
2. turns each annotated region (polygon, rectangle, circle, ellipse, or a flattened
   ``all_x``/``all_y`` polygon) into a pixel bounding box;
3. writes YOLO labels (``class cx cy w h``, normalised), links the images into a
   YOLO folder layout, and writes ``dataset.yaml``;
4. writes a dataset report (class distribution per split, skipped regions, missing
   images, filenames shared between splits) to ``results/vision/``.

Split policy: the official val file is the held-out **test** split, never used for
training or model selection. A seeded fraction of the official train file becomes
the **val** split used during training.

Usage:
    python -m vericlaim.vision.vehide [--root DIR] [--out DIR] [--link hardlink|copy]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from .. import config

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
LABEL_KEYS = ("class", "label", "name", "type", "damage")
EXIF_ORIENTATION_TAG = 0x0112
ROTATED_ORIENTATIONS = {5, 6, 7, 8}  # width and height are swapped once displayed


@dataclass(frozen=True)
class Box:
    """A labelled bounding box in pixel coordinates."""

    label: str
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class ImageRecord:
    """One annotated image: its filename and its boxes."""

    filename: str
    boxes: list[Box] = field(default_factory=list)


@dataclass
class SplitStats:
    """Counts gathered while writing one split."""

    images: int = 0
    images_missing: int = 0
    images_without_boxes: int = 0
    images_exif_rotated: int = 0
    images_unreadable: int = 0
    unreadable: list[dict[str, str]] = field(default_factory=list)
    boxes: int = 0
    boxes_clipped: int = 0
    boxes_degenerate: int = 0
    per_class: Counter = field(default_factory=Counter)


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _label(attrs: dict[str, Any], label_key: str | None) -> str | None:
    """Pick the class label from a region's attributes."""
    if label_key is not None:
        value = attrs.get(label_key)
        text = str(value).strip() if value is not None else ""
        return text or None
    for key in LABEL_KEYS:
        value = attrs.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for value in attrs.values():
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _shape_to_bounds(shape: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """Pixel bounds (x0, y0, x1, y1) of a VIA shape, or None if unsupported/empty."""
    name = shape.get("name")
    if name in ("polygon", "polyline") or "all_points_x" in shape:
        try:
            xs = [float(v) for v in shape.get("all_points_x") or []]
            ys = [float(v) for v in shape.get("all_points_y") or []]
        except (TypeError, ValueError):
            return None
        if not xs or len(xs) != len(ys):
            return None
        return min(xs), min(ys), max(xs), max(ys)
    if name == "rect":
        try:
            x, y, w, h = (float(shape[k]) for k in ("x", "y", "width", "height"))
        except (KeyError, TypeError, ValueError):
            return None
        return x, y, x + w, y + h
    if name == "circle":
        try:
            cx, cy, r = (float(shape[k]) for k in ("cx", "cy", "r"))
        except (KeyError, TypeError, ValueError):
            return None
        return cx - r, cy - r, cx + r, cy + r
    if name == "ellipse":
        try:
            cx, cy, rx, ry = (float(shape[k]) for k in ("cx", "cy", "rx", "ry"))
        except (KeyError, TypeError, ValueError):
            return None
        return cx - rx, cy - ry, cx + rx, cy + ry
    return None


def region_to_box(region: dict[str, Any], label_key: str | None = None) -> Box | None:
    """Convert one VIA region to a labelled box.

    Args:
        region: Either a standard VIA region (``shape_attributes`` +
            ``region_attributes``) or a flattened one (``all_x``, ``all_y``, label key).
        label_key: Attribute holding the class name. Guessed when None.

    Returns:
        The box, or None when the shape is unsupported or the label is missing.
    """
    if "shape_attributes" in region:
        bounds = _shape_to_bounds(region.get("shape_attributes") or {})
        label = _label(region.get("region_attributes") or {}, label_key)
    else:
        flat = {"all_points_x": region.get("all_x"), "all_points_y": region.get("all_y")}
        bounds = _shape_to_bounds(flat)
        attrs = {k: v for k, v in region.items() if k not in ("all_x", "all_y")}
        label = _label(attrs, label_key)
    if bounds is None or label is None:
        return None
    return Box(label, *bounds)


def parse_via(
    data: dict[str, Any] | list[Any], label_key: str | None = None
) -> tuple[list[ImageRecord], int]:
    """Parse a VIA annotation document.

    Args:
        data: Loaded JSON. Accepts the VIA project wrapper (``_via_img_metadata``),
            a dict of image entries, or a list of image entries.
        label_key: Attribute holding the class name. Guessed when None.

    Returns:
        The image records and the number of regions that could not be converted.
    """
    if isinstance(data, dict) and "_via_img_metadata" in data:
        data = data["_via_img_metadata"]
    entries = data.values() if isinstance(data, dict) else data
    records: list[ImageRecord] = []
    skipped = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        filename = entry.get("filename") or entry.get("name")
        if not filename:
            continue
        regions = entry.get("regions") or []
        if isinstance(regions, dict):  # VIA 1.x stores regions as {"0": {...}, ...}
            regions = list(regions.values())
        record = ImageRecord(filename=str(filename))
        for region in regions:
            box = region_to_box(region, label_key) if isinstance(region, dict) else None
            if box is None:
                skipped += 1
            else:
                record.boxes.append(box)
        records.append(record)
    return records, skipped


# --------------------------------------------------------------------------- #
# Dataset discovery
# --------------------------------------------------------------------------- #
def find_annotation_files(root: Path) -> dict[str, Path]:
    """Locate the official train and val VIA files under ``root``.

    Raises:
        FileNotFoundError: If either file is missing or ambiguous.
    """
    found: dict[str, list[Path]] = {"train": [], "val": []}
    for path in sorted(root.rglob("*.json")):
        name = path.name.lower()
        if "train" in name:
            found["train"].append(path)
        elif "val" in name:
            found["val"].append(path)
    for split, paths in found.items():
        if len(paths) != 1:
            raise FileNotFoundError(
                f"Expected exactly one {split} annotation file under {root}, found {len(paths)}: "
                f"{[str(p) for p in paths]}. Pass --train-json / --val-json."
            )
    return {split: paths[0] for split, paths in found.items()}


def index_images(root: Path) -> dict[str, Path]:
    """Map image filename to path for every image under ``root``.

    When the same filename exists twice, the first path in sorted order is kept and a
    warning is logged.
    """
    index: dict[str, Path] = {}
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in IMAGE_EXTENSIONS and path.is_file():
            if path.name in index:
                logger.warning("Duplicate image filename %s (keeping %s)", path.name, index[path.name])
                continue
            index[path.name] = path
    return index


def split_train_val(
    records: list[ImageRecord], val_fraction: float, seed: int
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Deterministically carve a validation split out of the official train records."""
    ordered = sorted(records, key=lambda r: r.filename)
    random.Random(seed).shuffle(ordered)
    n_val = round(len(ordered) * val_fraction)
    return ordered[n_val:], ordered[:n_val]


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
def image_size(path: Path) -> tuple[int, int, bool]:
    """Stored width and height of an image, and whether EXIF says it is displayed rotated.

    The image is fully decoded, so a truncated or corrupt file raises here (``OSError`` and other
    decoding errors) instead of reaching the training data. Truncated images are never loaded
    partially (``LOAD_TRUNCATED_IMAGES`` stays off).
    """
    with Image.open(path) as img:
        width, height = img.size
        orientation = img.getexif().get(EXIF_ORIENTATION_TAG, 1)
        img.load()
    return width, height, orientation in ROTATED_ORIENTATIONS


def to_yolo_line(box: Box, class_id: int, width: int, height: int) -> tuple[str | None, bool]:
    """Format one box as a YOLO label line.

    Returns:
        The line (None if the box is empty after clipping) and whether it was clipped.
    """
    x0, y0 = max(box.x0, 0.0), max(box.y0, 0.0)
    x1, y1 = min(box.x1, float(width)), min(box.y1, float(height))
    clipped = (x0, y0, x1, y1) != (box.x0, box.y0, box.x1, box.y1)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None, clipped
    cx, cy = (x0 + x1) / 2 / width, (y0 + y1) / 2 / height
    w, h = (x1 - x0) / width, (y1 - y0) / height
    return f"{class_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}", clipped


def _place_image(src: Path, dst: Path, link_mode: str) -> None:
    """Hard-link (no extra disk space) or copy an image into the YOLO layout."""
    if dst.exists():
        return
    if link_mode == "hardlink":
        try:
            os.link(src, dst)
            return
        except OSError:
            logger.debug("Hard link failed for %s, copying instead", src)
    shutil.copy2(src, dst)


def write_split(
    records: list[ImageRecord],
    split: str,
    images: dict[str, Path],
    classes: list[str],
    out_dir: Path,
    link_mode: str,
) -> SplitStats:
    """Write images and YOLO labels of one split under ``out_dir``."""
    class_ids = {name: i for i, name in enumerate(classes)}
    img_dir, lbl_dir = out_dir / "images" / split, out_dir / "labels" / split
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    stats = SplitStats()
    for record in records:
        src = images.get(Path(record.filename).name)
        if src is None:
            stats.images_missing += 1
            continue
        try:
            width, height, rotated = image_size(src)
        except Exception as exc:  # truncated or corrupt file: skipped and reported, never fatal
            stats.images_unreadable += 1
            stats.unreadable.append({"file": src.name, "reason": f"{type(exc).__name__}: {exc}"})
            logger.warning("Skipping unreadable image %s: %s", src.name, exc)
            continue
        stats.images_exif_rotated += rotated
        lines = []
        for box in record.boxes:
            line, clipped = to_yolo_line(box, class_ids[box.label], width, height)
            stats.boxes_clipped += clipped
            if line is None:
                stats.boxes_degenerate += 1
                continue
            lines.append(line)
            stats.per_class[box.label] += 1
        _place_image(src, img_dir / src.name, link_mode)
        (lbl_dir / f"{src.stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        stats.images += 1
        stats.boxes += len(lines)
        stats.images_without_boxes += not lines
    return stats


def write_dataset_yaml(out_dir: Path, classes: list[str]) -> Path:
    """Write the ultralytics dataset description (no YAML library needed)."""
    names = "\n".join(f"  {i}: {json.dumps(name)}" for i, name in enumerate(classes))
    text = (
        f"path: {json.dumps(out_dir.resolve().as_posix())}\n"
        "train: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n{names}\n"
    )
    path = out_dir / "dataset.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def convert(
    root: Path,
    out_dir: Path,
    train_json: Path | None = None,
    val_json: Path | None = None,
    val_fraction: float = config.VEHIDE_VAL_FRACTION,
    seed: int = config.SEED,
    link_mode: str = "hardlink",
    label_key: str | None = None,
) -> dict[str, Any]:
    """Convert VehiDE to a YOLO dataset and return the dataset report.

    Args:
        root: Dataset root (``VEHIDE_DIR``).
        out_dir: Output folder of the YOLO dataset (gitignored).
        train_json: Official train annotation file; searched under ``root`` if None.
        val_json: Official val annotation file (becomes the test split); searched if None.
        val_fraction: Share of official train records moved to the val split.
        seed: Seed of the train/val carve-out.
        link_mode: ``hardlink`` (falls back to copy) or ``copy``.
        label_key: Region attribute holding the class name; guessed if None.

    Returns:
        A JSON-serialisable report: classes, per-split counts, and leakage checks.
    """
    if train_json is None or val_json is None:
        found = find_annotation_files(root)
        train_json, val_json = train_json or found["train"], val_json or found["val"]
    train_records, skipped_train = parse_via(json.loads(train_json.read_text(encoding="utf-8")), label_key)
    test_records, skipped_test = parse_via(json.loads(val_json.read_text(encoding="utf-8")), label_key)
    train, val = split_train_val(train_records, val_fraction, seed)
    classes = sorted({b.label for r in train_records + test_records for b in r.boxes})
    images = index_images(root)
    logger.info("%d images indexed, %d classes: %s", len(images), len(classes), classes)

    splits = {"train": train, "val": val, "test": test_records}
    stats = {
        name: write_split(recs, name, images, classes, out_dir, link_mode) for name, recs in splits.items()
    }
    yaml_path = write_dataset_yaml(out_dir, classes)

    shared = {r.filename for r in train_records} & {r.filename for r in test_records}
    return {
        "source": {"handle": config.VEHIDE_HANDLE, "version": config.VEHIDE_VERSION, "license": "Apache-2.0"},
        "annotation_files": {"train": train_json.name, "test": val_json.name},
        "split_policy": (
            f"official val = test (held out); val = {val_fraction:.0%} of official train, seed {seed}"
        ),
        "classes": classes,
        "regions_skipped": {"official_train": skipped_train, "official_val": skipped_test},
        "filenames_in_both_official_splits": len(shared),
        "unreadable_images": {
            "count": sum(s.images_unreadable for s in stats.values()),
            "policy": "skipped and listed; truncated images are never loaded partially",
            "files": [{"split": name, **u} for name, s in stats.items() for u in s.unreadable],
        },
        "splits": {
            name: {
                "images": s.images,
                "images_missing": s.images_missing,
                "images_unreadable": s.images_unreadable,
                "images_without_boxes": s.images_without_boxes,
                "images_exif_rotated": s.images_exif_rotated,
                "boxes": s.boxes,
                "boxes_clipped": s.boxes_clipped,
                "boxes_degenerate": s.boxes_degenerate,
                "per_class": dict(sorted(s.per_class.items())),
            }
            for name, s in stats.items()
        },
        "dataset_yaml": yaml_path.name,
    }


def main() -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="VehiDE VIA annotations -> YOLO dataset")
    parser.add_argument("--root", type=Path, default=config.VEHIDE_DIR, help="dataset root (VEHIDE_DIR)")
    parser.add_argument("--out", type=Path, default=config.VEHIDE_YOLO_DIR, help="YOLO dataset output")
    parser.add_argument("--train-json", type=Path, default=None)
    parser.add_argument("--val-json", type=Path, default=None)
    parser.add_argument("--label-key", default=None, help="region attribute holding the class name")
    parser.add_argument("--link", choices=["hardlink", "copy"], default="hardlink")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    report = convert(
        args.root, args.out, args.train_json, args.val_json, link_mode=args.link, label_key=args.label_key
    )
    config.VISION_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = config.VISION_RESULTS_DIR / "vehide_dataset.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Report written to %s", report_path)
    for name, split in report["splits"].items():
        logger.info(
            "%-5s images=%d boxes=%d missing=%d",
            name,
            split["images"],
            split["boxes"],
            split["images_missing"],
        )


if __name__ == "__main__":
    main()
