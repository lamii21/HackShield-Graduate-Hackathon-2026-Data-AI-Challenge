"""VehiDE VIA -> YOLO converter, on a tiny fixture generated at test time (no real images)."""

import json
from pathlib import Path

import pytest
from PIL import Image

from vericlaim.vision import vehide


def _poly(xs, ys, label=None):
    return {
        "shape_attributes": {"name": "polygon", "all_points_x": xs, "all_points_y": ys},
        "region_attributes": {"class": label} if label else {},
    }


def _rect(x, y, w, h, label):
    return {
        "shape_attributes": {"name": "rect", "x": x, "y": y, "width": w, "height": h},
        "region_attributes": {"class": label},
    }


@pytest.fixture
def vehide_root(tmp_path: Path) -> Path:
    """A miniature dataset with both VIA variants and every edge case the converter handles."""
    root = tmp_path / "vehide"
    (root / "image").mkdir(parents=True)
    (root / "validation").mkdir()
    (root / "annotations").mkdir()
    for rel, size in {
        "image/a.jpg": (100, 50),
        "image/b.png": (80, 80),
        "image/c.jpg": (60, 40),
        "validation/v.jpg": (100, 100),
    }.items():
        Image.new("RGB", size, (120, 120, 120)).save(root / rel)

    train = {
        "a.jpg1234": {
            "filename": "a.jpg",
            "regions": [
                _poly([10, 30, 30, 10], [10, 10, 30, 30], "dent"),
                _rect(50, 0, 20, 10, "scratch"),
                {
                    "shape_attributes": {"name": "point", "cx": 1, "cy": 1},
                    "region_attributes": {"class": "dent"},
                },
                _poly([1, 2, 3], [1, 2, 3]),  # no label
            ],
        },
        # VIA 1.x style: regions as a dict; one box overflows the image, one is fully outside it.
        "b.png99": {
            "filename": "b.png",
            "regions": {"0": _rect(70, 70, 30, 30, "dent"), "1": _rect(90, 90, 5, 5, "dent")},
        },
        "c.jpg7": {"filename": "c.jpg", "regions": []},
        "missing.jpg1": {"filename": "missing.jpg", "regions": [_rect(0, 0, 5, 5, "dent")]},
    }
    # Flattened variant, as a list of entries.
    val = [{"name": "v.jpg", "regions": [{"all_x": [0, 50], "all_y": [0, 100], "class": "glass"}]}]
    (root / "annotations" / "0Train_via_annos.json").write_text(json.dumps(train), encoding="utf-8")
    (root / "annotations" / "0Val_via_annos.json").write_text(json.dumps(val), encoding="utf-8")
    return root


def test_region_shapes_and_labels():
    assert vehide.region_to_box(_poly([10, 30], [5, 25], "dent")) == vehide.Box("dent", 10, 5, 30, 25)
    assert vehide.region_to_box(_rect(1, 2, 3, 4, "scratch")) == vehide.Box("scratch", 1, 2, 4, 6)
    circle = {
        "shape_attributes": {"name": "circle", "cx": 10, "cy": 10, "r": 2},
        "region_attributes": {"label": "x"},
    }
    assert vehide.region_to_box(circle) == vehide.Box("x", 8, 8, 12, 12)
    ellipse = {
        "shape_attributes": {"name": "ellipse", "cx": 10, "cy": 10, "rx": 3, "ry": 1},
        "region_attributes": {"class": "y"},
    }
    assert vehide.region_to_box(ellipse) == vehide.Box("y", 7, 9, 13, 11)
    assert vehide.region_to_box({"all_x": ["1", "4"], "all_y": ["2", "8"], "class": "z"}) == vehide.Box(
        "z", 1, 2, 4, 8
    )
    assert vehide.region_to_box(_poly([1, 2], [1, 2])) is None  # no label
    assert (
        vehide.region_to_box({"shape_attributes": {"name": "point"}, "region_attributes": {"class": "a"}})
        is None
    )
    assert vehide.region_to_box(_poly([1, 2], [1], "a")) is None  # mismatched coordinates


def test_yolo_line_is_normalised_and_clipped():
    line, clipped = vehide.to_yolo_line(vehide.Box("dent", 10, 10, 30, 30), 0, 100, 50)
    assert (line, clipped) == ("0 0.200000 0.400000 0.200000 0.400000", False)
    line, clipped = vehide.to_yolo_line(vehide.Box("dent", 70, 70, 100, 100), 1, 80, 80)
    assert (line, clipped) == ("1 0.937500 0.937500 0.125000 0.125000", True)
    assert vehide.to_yolo_line(vehide.Box("dent", 90, 90, 95, 95), 0, 80, 80) == (None, True)


def test_convert_end_to_end(vehide_root: Path, tmp_path: Path):
    out = tmp_path / "yolo"
    report = vehide.convert(vehide_root, out, val_fraction=0.25, seed=42, link_mode="copy")

    assert report["classes"] == ["dent", "glass", "scratch"]
    assert report["regions_skipped"] == {"official_train": 2, "official_val": 0}
    assert report["filenames_in_both_official_splits"] == 0
    splits = report["splits"]
    # Official val becomes the held-out test split, untouched.
    assert splits["test"]["images"] == 1 and splits["test"]["per_class"] == {"glass": 1}
    # Official train is partitioned into train + val; the missing image is counted, not crashed on.
    assert splits["train"]["images"] + splits["val"]["images"] == 3
    assert splits["train"]["images_missing"] + splits["val"]["images_missing"] == 1
    assert sum(s["boxes_degenerate"] for s in splits.values()) == 1
    assert sum(s["images_without_boxes"] for s in splits.values()) == 1

    label_a = next(out.glob("labels/*/a.txt")).read_text(encoding="utf-8").splitlines()
    assert label_a == ["0 0.200000 0.400000 0.200000 0.400000", "2 0.600000 0.100000 0.200000 0.200000"]
    assert (out / "images" / "test" / "v.jpg").is_file()
    assert (out / "labels" / "test" / "v.txt").read_text(
        encoding="utf-8"
    ) == "1 0.250000 0.500000 0.500000 1.000000\n"
    yaml_text = (out / "dataset.yaml").read_text(encoding="utf-8")
    assert "test: images/test" in yaml_text and '2: "scratch"' in yaml_text


def test_train_val_split_is_deterministic_partition():
    records = [vehide.ImageRecord(f"img{i:02d}.jpg") for i in range(20)]
    train1, val1 = vehide.split_train_val(records, 0.1, seed=42)
    train2, val2 = vehide.split_train_val(list(reversed(records)), 0.1, seed=42)
    assert [r.filename for r in val1] == [r.filename for r in val2]  # input order does not matter
    assert len(val1) == 2
    assert {r.filename for r in train1} | {r.filename for r in val1} == {r.filename for r in records}
    assert not {r.filename for r in train1} & {r.filename for r in val1}


def test_annotation_discovery_rejects_ambiguity(vehide_root: Path):
    found = vehide.find_annotation_files(vehide_root)
    assert found["train"].name == "0Train_via_annos.json" and found["val"].name == "0Val_via_annos.json"
    (vehide_root / "annotations" / "extra_train.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        vehide.find_annotation_files(vehide_root)


def test_truncated_image_is_skipped_and_reported(vehide_root: Path, tmp_path: Path):
    """One corrupt VehiDE file must not stop the conversion; it is listed with its reason."""
    full = (vehide_root / "image" / "a.jpg").read_bytes()
    (vehide_root / "image" / "a.jpg").write_bytes(full[: len(full) // 3])
    out = tmp_path / "yolo"
    report = vehide.convert(vehide_root, out, val_fraction=0.25, seed=42, link_mode="copy")

    bad = report["unreadable_images"]
    assert bad["count"] == 1 and bad["files"][0]["file"] == "a.jpg"
    assert "truncated" in bad["files"][0]["reason"].lower()
    assert sum(s["images_unreadable"] for s in report["splits"].values()) == 1
    assert not list(out.glob("images/*/a.jpg")) and not list(out.glob("labels/*/a.txt"))
    assert report["splits"]["train"]["images"] + report["splits"]["val"]["images"] == 2
