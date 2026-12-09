"""The onnx-backend comparison never leaves the global image backend changed."""

import pytest

from vericlaim import config
from vericlaim.eval import onnx_backend
from vericlaim.eval.real_photos import image_backend


def test_backend_switch_is_restored():
    before = config.IMAGE_BACKEND
    with image_backend("onnx"):
        assert config.IMAGE_BACKEND == "onnx"
    assert config.IMAGE_BACKEND == before


def test_backend_switch_is_restored_on_error():
    before = config.IMAGE_BACKEND
    with pytest.raises(RuntimeError), image_backend("onnx"):
        raise RuntimeError
    assert config.IMAGE_BACKEND == before


def test_run_refuses_without_model(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "YOLO_ONNX", tmp_path / "missing.onnx")
    with pytest.raises(FileNotFoundError):
        onnx_backend.run(out=tmp_path / "out.json")
    assert not (tmp_path / "out.json").exists()
