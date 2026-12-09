"""Training script helpers that run without the optional vision dependencies."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from vericlaim.vision import train_yolo


def test_heavy_dependencies_are_imported_lazily():
    """Importing the vision modules must not load torch or ultralytics (tests and demo stay light)."""
    code = (
        "import sys, vericlaim.vision.train_yolo, vericlaim.vision.vehide; "
        "loaded = {'torch', 'ultralytics'} & set(sys.modules); "
        "sys.exit(f'loaded eagerly: {loaded}' if loaded else 0)"
    )
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src}
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_summarize_metrics_per_class():
    fake = SimpleNamespace(
        box=SimpleNamespace(map50=0.51234, map=0.30001, mp=0.6, mr=0.45, ap50=[0.7, 0.2], ap=[0.4, 0.1]),
        ap_class_index=[0, 2],  # class 1 absent from the test split
        names={0: "dent", 1: "glass", 2: "scratch"},
    )
    summary = train_yolo.summarize_metrics(fake)
    assert summary["map50"] == 0.5123 and summary["map50_95"] == 0.3
    assert summary["per_class"] == {
        "dent": {"map50": 0.7, "map50_95": 0.4},
        "scratch": {"map50": 0.2, "map50_95": 0.1},
    }
