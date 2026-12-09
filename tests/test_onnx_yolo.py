"""ONNX image backend: letterbox, NMS and decoding in numpy, plus a real onnxruntime session.

No trained model is needed: the session test uses a tiny ONNX file encoded here by hand (a
constant output), and the parity test against ultralytics only runs when the Kaggle outputs
were imported locally (``models/vehide-yolo.onnx`` and ``models/vehide-samples/``).
"""

import json
import logging
import struct
from pathlib import Path

import numpy as np
import pytest

from vericlaim import config
from vericlaim.agents import image_agent
from vericlaim.vision import onnx_yolo
from vericlaim.vision.onnx_yolo import Letterbox, decode, letterbox, nms, resize_bilinear

ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# Minimal protobuf writer for an ONNX model (the `onnx` package is not a dependency)
# --------------------------------------------------------------------------- #
def _varint(n: int) -> bytes:
    out = b""
    while True:
        b, n = n & 0x7F, n >> 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _int(field: int, value: int) -> bytes:
    return _varint(field << 3) + _varint(value)


def _bytes(field: int, value: bytes | str) -> bytes:
    data = value.encode() if isinstance(value, str) else value
    return _varint(field << 3 | 2) + _varint(len(data)) + data


def _value_info(name: str, dims: list[int]) -> bytes:
    shape = b"".join(_bytes(1, _int(1, d)) for d in dims)
    tensor_type = _int(1, 1) + _bytes(2, shape)  # elem_type FLOAT
    return _bytes(1, name) + _bytes(2, _bytes(1, tensor_type))


def constant_model(output: np.ndarray, names: dict[int, str], imgsz: int = 64) -> bytes:
    """An ONNX model with input ``images`` (1x3xSxS) whose output ``output0`` is a fixed tensor."""
    out = np.ascontiguousarray(output, dtype=np.float32)
    tensor = b"".join(_int(1, d) for d in out.shape) + _int(2, 1) + _bytes(8, "const")
    tensor += _bytes(9, b"".join(struct.pack("<f", v) for v in out.ravel()))
    node = _bytes(1, "const") + _bytes(2, "output0") + _bytes(4, "Identity")
    graph = (
        _bytes(1, node)
        + _bytes(2, "g")
        + _bytes(5, tensor)
        + _bytes(11, _value_info("images", [1, 3, imgsz, imgsz]))
        + _bytes(12, _value_info("output0", list(out.shape)))
    )
    meta = [("names", repr(names)), ("imgsz", repr([imgsz, imgsz]))]
    return (
        _int(1, 7)
        + _bytes(7, graph)
        + _bytes(8, _bytes(1, "") + _int(2, 12))
        + b"".join(_bytes(14, _bytes(1, k) + _bytes(2, v)) for k, v in meta)
    )


def _raw_output(rows: list[tuple[float, float, float, float, list[float]]]) -> np.ndarray:
    """Model output (1, 4 + classes, anchors) from (cx, cy, w, h, class scores) rows."""
    return np.array([[cx, cy, w, h, *scores] for cx, cy, w, h, scores in rows], dtype=np.float32).T[None]


# --------------------------------------------------------------------------- #
# Pure numpy pieces
# --------------------------------------------------------------------------- #
def test_resize_bilinear_follows_opencv_convention():
    img = np.array([[0, 100], [100, 200]], dtype=np.uint8)[..., None]
    out = resize_bilinear(img, 4, 4)[..., 0]
    assert out[0].tolist() == [0, 25, 75, 100]
    assert out[:, 0].tolist() == [0, 25, 75, 100]
    flat = np.full((7, 9, 3), 42, dtype=np.uint8)
    assert (resize_bilinear(flat, 20, 3) == 42).all()


def test_letterbox_geometry_and_padding():
    img = np.zeros((500, 1000, 3), dtype=np.uint8)
    out, g = letterbox(img, 640)
    assert out.shape == (640, 640, 3)
    assert g == Letterbox(gain=0.64, pad_x=0, pad_y=160, width=1000, height=500)
    assert (out[:160] == 114).all() and (out[480:] == 114).all() and (out[160:480] == 0).all()


def test_nms_keeps_best_of_overlapping_boxes():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=np.float32)
    keep = nms(boxes, np.array([0.6, 0.9, 0.5]), iou_threshold=0.5)
    assert keep.tolist() == [1, 2]
    assert nms(boxes, np.array([0.6, 0.9, 0.5]), iou_threshold=0.9).tolist() == [1, 0, 2]


def test_decode_thresholds_class_aware_nms_and_maps_back():
    rows = [
        (320, 320, 100, 50, [0.90, 0.05]),  # kept
        (322, 321, 100, 50, [0.80, 0.10]),  # same class, overlaps the first: suppressed
        (321, 320, 100, 50, [0.10, 0.70]),  # other class, same place: kept (class-aware)
        (100, 300, 20, 20, [0.20, 0.10]),  # below the confidence threshold
    ]
    geometry = Letterbox(gain=0.64, pad_x=0, pad_y=160, width=1000, height=500)
    boxes, scores, classes = decode(_raw_output(rows), geometry, conf=0.25, iou=0.7, max_det=300)
    assert classes.tolist() == [0, 1]
    assert scores.tolist() == pytest.approx([0.9, 0.7])
    # (270, 295, 370, 345) in input pixels -> original image: x / 0.64, (y - 160) / 0.64.
    assert boxes[0].tolist() == pytest.approx([421.875, 210.9375, 578.125, 289.0625])
    _, _, top1 = decode(_raw_output(rows), geometry, conf=0.25, iou=0.7, max_det=1)
    assert top1.tolist() == [0]


def test_decode_clips_to_image_and_handles_no_detection():
    geometry = Letterbox(gain=1.0, pad_x=0, pad_y=0, width=64, height=64)
    boxes, _, _ = decode(_raw_output([(2, 2, 20, 20, [0.9])]), geometry, conf=0.25, iou=0.7, max_det=300)
    assert boxes[0].tolist() == pytest.approx([0, 0, 12, 12])
    boxes, scores, _ = decode(_raw_output([(2, 2, 2, 2, [0.1])]), geometry, conf=0.25, iou=0.7, max_det=300)
    assert boxes.shape == (0, 4) and scores.size == 0


# --------------------------------------------------------------------------- #
# Real onnxruntime session, through the image agent
# --------------------------------------------------------------------------- #
@pytest.fixture
def tiny_model(tmp_path: Path) -> Path:
    rows = [(32, 32, 16, 16, [0.05, 0.9]), (10, 30, 4, 4, [0.6, 0.1]), (50, 50, 2, 2, [0.1, 0.1])]
    path = tmp_path / "tiny.onnx"
    path.write_bytes(constant_model(_raw_output(rows), {0: "scratch", 1: "dent"}))
    return path


def test_onnx_session_reads_metadata_and_detects(tiny_model):
    model = onnx_yolo.OnnxYolo(tiny_model)
    assert model.imgsz == 64 and model.names == ["scratch", "dent"]
    img = np.full((128, 128, 3), 200, dtype=np.uint8)  # gain 0.5: boxes are doubled
    boxes, scores, classes = model.predict(img)
    assert classes.tolist() == [1, 0]
    assert boxes[0].tolist() == pytest.approx([48, 48, 80, 80])


def test_image_agent_onnx_backend(tiny_model, monkeypatch):
    monkeypatch.setattr(config, "IMAGE_BACKEND", "onnx")
    monkeypatch.setattr(config, "YOLO_ONNX", tiny_model)
    detector = image_agent.get_detector()
    assert detector.name == "yolo-vehide-onnx"
    assert image_agent.get_detector() is detector  # one session per model file
    dets = detector.detect(np.full((128, 256, 3), 200, dtype=np.uint8))
    assert [d.label for d in dets] == ["dent", "scratch"]
    assert dets[0].bbox == pytest.approx((0.375, 0.25, 0.625, 0.75))  # gain 0.25, 16 px top pad
    assert dets[0].area_ratio == pytest.approx(0.125)


@pytest.mark.parametrize("backend", ["onnx", "yolo", "nonsense"])
def test_missing_model_falls_back_to_heuristic(backend, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(config, "IMAGE_BACKEND", backend)
    monkeypatch.setattr(config, "YOLO_ONNX", tmp_path / "absent.onnx")
    monkeypatch.setattr(config, "YOLO_WEIGHTS", tmp_path / "absent.pt")
    with caplog.at_level(logging.WARNING):
        assert isinstance(image_agent.get_detector(), image_agent.HeuristicDetector)
    assert "heuristic" in caplog.text


# --------------------------------------------------------------------------- #
# Parity with ultralytics on the Kaggle reference samples (local only)
# --------------------------------------------------------------------------- #
SAMPLES = config.MODELS_DIR / "vehide-samples"


@pytest.mark.skipif(
    not (config.YOLO_ONNX.is_file() and (SAMPLES / "predictions_onnx.json").is_file()),
    reason="Kaggle outputs not imported (scripts/import_kaggle_outputs.py)",
)
def test_parity_with_ultralytics_on_reference_samples():
    from PIL import Image

    ref = json.loads((SAMPLES / "predictions_onnx.json").read_text(encoding="utf-8"))
    model = onnx_yolo.OnnxYolo(config.YOLO_ONNX, conf=ref["conf"], iou=ref["iou"])
    for name, expected in ref["predictions"].items():
        img = np.asarray(Image.open(SAMPLES / "images" / name).convert("RGB"))
        boxes, scores, classes = model.predict(img)
        for e in (e for e in expected if e["confidence"] >= ref["conf"] + 0.05):
            x0, y0, x1, y1 = e["xyxy"]
            ix = np.clip(np.minimum(boxes[:, 2], x1) - np.maximum(boxes[:, 0], x0), 0, None)
            iy = np.clip(np.minimum(boxes[:, 3], y1) - np.maximum(boxes[:, 1], y0), 0, None)
            union = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1]) + (x1 - x0) * (y1 - y0)
            iou = ix * iy / (union - ix * iy)
            match = (iou > 0.9) & (classes == e["class_id"]) & (np.abs(scores - e["confidence"]) < 0.03)
            assert match.any(), f"{name}: no local box matches {e}"
