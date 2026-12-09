"""The Kaggle training notebook: well-formed, stripped, and converting boxes like the repository module."""

import ast
import json
import random
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from vericlaim.vision import vehide

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks" / "vehide_train_kaggle.ipynb"


@pytest.fixture(scope="module")
def notebook() -> dict:
    return json.loads(NOTEBOOK.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def helpers(notebook) -> dict:
    """Namespace after running only the notebook's pure conversion-helper cell."""
    cell = next(
        "".join(c["source"])
        for c in notebook["cells"]
        if c["cell_type"] == "code" and "def region_to_box" in "".join(c["source"])
    )
    ns: dict[str, Any] = {"dataclass": dataclass, "field": field, "random": random, "Any": Any}
    exec(compile(cell, "notebook-helpers", "exec"), ns)
    return ns


def test_notebook_is_valid_and_stripped(notebook):
    assert notebook["nbformat"] == 4
    code = [c for c in notebook["cells"] if c["cell_type"] == "code"]
    assert code
    for cell in code:
        assert cell["outputs"] == [] and cell["execution_count"] is None
        ast.parse("".join(cell["source"]))


def test_notebook_keeps_test_split_out_of_training(notebook):
    text = "".join("".join(c["source"]) for c in notebook["cells"])
    assert '"test": official["val"]' in text  # official val annotations = held-out test split
    assert "time=TRAIN_HOURS" in text and "opset=ONNX_OPSET" in text
    assert 'OUT_DIR = Path("/kaggle/working/vehide_outputs")' in text
    assert 'WORK_DIR = Path("/tmp/vericlaim")' in text  # the converted dataset is not kept as output


REGIONS = [
    {"all_x": [10, 30, 30, 10], "all_y": [5, 5, 25, 25], "class": "tray_son"},
    {"all_x": [1], "all_y": []},
    {
        "shape_attributes": {"name": "polygon", "all_points_x": [1, 9, 4], "all_points_y": [2, 3, 8]},
        "region_attributes": {"class": "mop_lom"},
    },
    {
        "shape_attributes": {"name": "rect", "x": 90, "y": 40, "width": 30, "height": 30},
        "region_attributes": {"label": "rach"},
    },
    {"shape_attributes": {"name": "ellipse", "cx": 5, "cy": 5, "rx": 2, "ry": 3}, "region_attributes": {}},
    {"shape_attributes": {"name": "point", "cx": 1, "cy": 1}, "region_attributes": {"class": "x"}},
]


@pytest.mark.parametrize("region", REGIONS)
def test_region_conversion_matches_module(helpers, region):
    mine, ref = helpers["region_to_box"](region), vehide.region_to_box(region)
    assert (mine is None) == (ref is None)
    if ref is not None:
        assert (mine.label, mine.x0, mine.y0, mine.x1, mine.y1) == (ref.label, ref.x0, ref.y0, ref.x1, ref.y1)
        assert helpers["to_yolo_line"](mine, 3, 100, 50) == vehide.to_yolo_line(ref, 3, 100, 50)


def test_parse_and_split_match_module(helpers):
    doc = {f"img{i}.jpg": {"name": f"img{i}.jpg", "regions": REGIONS[:2]} for i in range(40)}
    mine, skipped = helpers["parse_via"](doc)
    ref, ref_skipped = vehide.parse_via(doc)
    assert skipped == ref_skipped == 40
    assert [r.filename for r in mine] == [r.filename for r in ref]
    train, val = helpers["split_train_val"](mine, 0.1, 42)
    ref_train, ref_val = vehide.split_train_val(ref, 0.1, 42)
    assert [r.filename for r in val] == [r.filename for r in ref_val] and len(val) == 4
    assert [r.filename for r in train] == [r.filename for r in ref_train]


def test_frame_vote(helpers):
    box = helpers["Box"]
    # Stored 1200x800 image, displayed 800x1200 after a 90-degree EXIF rotation.
    assert helpers["frame_vote"]([box("d", 10, 900, 790, 1190)], 1200, 800) == "displayed"
    assert helpers["frame_vote"]([box("d", 900, 10, 1190, 790)], 1200, 800) == "stored"
    assert helpers["frame_vote"]([box("d", 10, 10, 50, 50)], 1200, 800) == "both"


def test_notebook_survives_corrupt_images_and_fails_fast(notebook):
    """Lessons from the first Kaggle run: one truncated image stopped everything after 25 minutes."""
    cells = ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]
    text = "\n".join(cells)
    assert "LOAD_TRUNCATED_IMAGES" not in text  # a half-decoded image never reaches training
    assert '"status": "unreadable"' in text and '"unreadable_images"' in text
    assert "pool.imap(convert_one" in text and "PROGRESS_EVERY" in text
    assert "EXIF orientation:" not in text  # no separate sequential EXIF scan: one read per image
    smoke = next(i for i, c in enumerate(cells) if c.startswith("# GPU smoke run"))
    full = next(i for i, c in enumerate(cells) if "run_conversion(split_jobs, DATA_DIR)" in c)
    assert smoke < full and "run_conversion(smoke_jobs" in cells[smoke]  # smoke run before the full pass


def test_notebook_also_runs_on_colab(notebook):
    """Plan B when the Kaggle GPU queue is long: same notebook on Colab, Kaggle paths unchanged."""
    text = "".join("".join(c["source"]) for c in notebook["cells"])
    assert 'ON_COLAB = "COLAB_RELEASE_TAG" in os.environ or "google.colab" in sys.modules' in text
    assert 'OUT_DIR = Path("/content/vehide_outputs")' in text
    assert 'kagglehub.dataset_download(f"{VEHIDE_HANDLE}/versions/{VEHIDE_VERSION}")' in text
    assert 'KAGGLEHUB_VERSION = "1.0.3"' in text and "VEHIDE_VERSION = 1" in text
    assert "shutil.make_archive(str(OUT_DIR)" in text  # one zip for scripts/import_kaggle_outputs.py
    assert "KAGGLE_KEY" in text and "userdata.get" in text  # credentials from Colab secrets only


def _settings(notebook, monkeypatch, env: dict[str, str], colab_module: bool) -> dict:
    """Run the settings cell under a fake environment and return its variables."""
    for var in ("COLAB_RELEASE_TAG", "KAGGLE_KERNEL_RUN_TYPE"):
        monkeypatch.delenv(var, raising=False)
    for var, value in env.items():
        monkeypatch.setenv(var, value)
    if colab_module:
        monkeypatch.setitem(sys.modules, "google.colab", types.ModuleType("google.colab"))
    else:
        monkeypatch.delitem(sys.modules, "google.colab", raising=False)
    cell = next(
        "".join(c["source"]) for c in notebook["cells"] if "".join(c["source"]).startswith("# Settings")
    )
    scope: dict = {}
    exec(compile(cell, "settings", "exec"), scope)  # noqa: S102 - our own notebook cell
    return scope


@pytest.mark.parametrize(
    ("env", "colab_module", "expected"),
    [
        ({"KAGGLE_KERNEL_RUN_TYPE": "Batch"}, False, "kaggle"),
        ({"COLAB_RELEASE_TAG": "release-colab-x"}, False, "colab"),
        ({}, True, "colab"),
        ({"COLAB_RELEASE_TAG": "x", "KAGGLE_KERNEL_RUN_TYPE": "Interactive"}, False, "colab"),
        ({}, False, "other"),
    ],
)
def test_environment_detection(notebook, monkeypatch, env, colab_module, expected):
    s = _settings(notebook, monkeypatch, env, colab_module)
    got = "colab" if s["ON_COLAB"] else "kaggle" if s["ON_KAGGLE"] else "other"
    assert got == expected
    assert not (s["ON_COLAB"] and s["ON_KAGGLE"])
    if expected == "colab":
        assert s["OUT_DIR"] == Path("/content/vehide_outputs") and s["WORK_DIR"] == Path("/content/work")
    else:
        assert s["OUT_DIR"] == Path("/kaggle/working/vehide_outputs")
