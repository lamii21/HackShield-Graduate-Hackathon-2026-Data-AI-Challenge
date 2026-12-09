"""Importing the Kaggle notebook outputs: SHA-256 check, destinations, safe zip extraction."""

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

from vericlaim import config

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "import_kaggle_outputs.py"


@pytest.fixture
def importer(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("import_kaggle_outputs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repo = tmp_path / "repo"
    monkeypatch.setattr(config, "ROOT", repo)
    monkeypatch.setattr(config, "YOLO_ONNX", repo / "models" / "vehide-yolo.onnx")
    monkeypatch.setattr(config, "YOLO_WEIGHTS", repo / "models" / "vehide-yolo.pt")
    monkeypatch.setattr(config, "VISION_RESULTS_DIR", repo / "results" / "vision")
    monkeypatch.setattr(module, "SAMPLES_DIR", repo / "models" / "vehide-samples")
    return module


def _kaggle_output(root: Path, sha: str | None = None) -> Path:
    out = root / "vehide_outputs"
    (out / "plots").mkdir(parents=True)
    (out / "samples" / "images").mkdir(parents=True)
    (out / "best.onnx").write_bytes(b"onnx-bytes")
    (out / "best.pt").write_bytes(b"pt-bytes")
    (out / "dataset_report.json").write_text("{}")
    (out / "plots" / "vehide_test_BoxPR_curve.png").write_bytes(b"png")
    (out / "samples" / "images" / "x.jpg").write_bytes(b"jpg")
    sha = sha or hashlib.sha256(b"onnx-bytes").hexdigest()
    metrics = {"onnx": {"sha256": sha, "size_mb": 0.0}, "test": {"map50": 0.5, "map50_95": 0.3}}
    (out / "metrics.json").write_text(json.dumps(metrics))
    return out


def test_import_places_every_file(importer, tmp_path):
    src = importer.find_outputs(_kaggle_output(tmp_path / "download"))
    done = importer.import_outputs(src)
    assert done["best.onnx"] == "models/vehide-yolo.onnx"
    assert done["metrics.json"] == "results/vision/vehide_metrics.json"
    assert done["plots/vehide_test_BoxPR_curve.png"] == "results/vision/vehide_test_BoxPR_curve.png"
    assert done["samples/"] == "models/vehide-samples/"
    assert config.YOLO_ONNX.read_bytes() == b"onnx-bytes"
    assert (config.ROOT / "models" / "vehide-samples" / "images" / "x.jpg").is_file()


def test_import_refuses_a_model_that_does_not_match_its_hash(importer, tmp_path):
    src = _kaggle_output(tmp_path / "download", sha="0" * 64)
    with pytest.raises(SystemExit, match="does not match"):
        importer.import_outputs(src)
    assert not config.YOLO_ONNX.exists()


def test_zip_with_path_traversal_is_refused(importer, tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../outside.txt", "x")
    with pytest.raises(SystemExit, match="Unsafe path"):
        importer.safe_extract(archive, tmp_path / "x")
    assert not (tmp_path / "outside.txt").exists()
