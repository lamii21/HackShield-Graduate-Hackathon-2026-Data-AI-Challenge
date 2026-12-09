"""YOLO detector exported to ONNX, run with onnxruntime and numpy only (no torch, no ultralytics).

The model comes from ``notebooks/vehide_train_kaggle.ipynb`` (ultralytics export, opset 12,
static 640x640 input, output ``(1, 4 + classes, anchors)`` with boxes as centre x, centre y,
width, height in input pixels, then one score per class). Pre- and post-processing follow
ultralytics' own predictor so that both give the same boxes on the same pixels:

- letterbox: keep the aspect ratio, bilinear resize (OpenCV ``INTER_LINEAR`` convention),
  pad with grey 114, centred;
- decoding: best class per anchor, confidence threshold, class-aware non-maximum
  suppression, at most ``max_det`` boxes, then boxes mapped back to the original image.

``onnxruntime`` is imported only when a model is loaded; it is installed with PyMuPDF.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PAD_VALUE = 114
MAX_NMS_CANDIDATES = 30000
CLASS_OFFSET = 7680.0  # shifts boxes of different classes apart so one NMS pass is class-aware


@dataclass(frozen=True)
class Letterbox:
    """Geometry of one letterbox transform, needed to map boxes back."""

    gain: float
    pad_x: int
    pad_y: int
    width: int
    height: int


def resize_bilinear(img: np.ndarray, new_w: int, new_h: int) -> np.ndarray:
    """Bilinear resize with OpenCV's ``INTER_LINEAR`` sampling (half-pixel centres, edge clamp).

    Args:
        img: HxWxC uint8 image.
        new_w: Output width.
        new_h: Output height.

    Returns:
        The resized uint8 image.
    """
    h, w = img.shape[:2]

    def axis(n_out: int, n_in: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        src = (np.arange(n_out, dtype=np.float64) + 0.5) * (n_in / n_out) - 0.5
        src = np.clip(src, 0, n_in - 1)
        i0 = np.floor(src).astype(np.int64)
        i1 = np.minimum(i0 + 1, n_in - 1)
        return i0, i1, (src - i0)

    x0, x1, wx = axis(new_w, w)
    y0, y1, wy = axis(new_h, h)
    f = img.astype(np.float32)
    top = f[y0][:, x0] * (1 - wx)[None, :, None] + f[y0][:, x1] * wx[None, :, None]
    bottom = f[y1][:, x0] * (1 - wx)[None, :, None] + f[y1][:, x1] * wx[None, :, None]
    out = top * (1 - wy)[:, None, None] + bottom * wy[:, None, None]
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def letterbox(img: np.ndarray, size: int) -> tuple[np.ndarray, Letterbox]:
    """Resize ``img`` into a ``size`` x ``size`` square without distortion, padding with grey.

    Args:
        img: HxWx3 uint8 RGB image.
        size: Side of the square model input.

    Returns:
        The padded image and the transform geometry.
    """
    h, w = img.shape[:2]
    gain = min(size / h, size / w)
    new_w, new_h = round(w * gain), round(h * gain)
    resized = img if (new_w, new_h) == (w, h) else resize_bilinear(img, new_w, new_h)
    dw, dh = (size - new_w) / 2, (size - new_h) / 2
    top, left = round(dh - 0.1), round(dw - 0.1)
    out = np.full((size, size, 3), PAD_VALUE, dtype=np.uint8)
    out[top : top + new_h, left : left + new_w] = resized
    return out, Letterbox(gain=gain, pad_x=left, pad_y=top, width=w, height=h)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> np.ndarray:
    """Greedy non-maximum suppression.

    Args:
        boxes: Nx4 array of x0, y0, x1, y1.
        scores: N scores.
        iou_threshold: Boxes overlapping a kept box by more than this IoU are dropped.

    Returns:
        Indices of the kept boxes, highest score first.
    """
    order = np.argsort(-scores, kind="stable")
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        rest = order[1:]
        xx0 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy0 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx1 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy1 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        iou = inter / (areas[i] + areas[rest] - inter + 1e-9)
        order = rest[iou <= iou_threshold]
    return np.asarray(keep, dtype=np.int64)


def decode(
    output: np.ndarray, geometry: Letterbox, conf: float, iou: float, max_det: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Turn the raw model output into final boxes in original-image pixels.

    Args:
        output: Model output of shape ``(1, 4 + classes, anchors)``.
        geometry: Letterbox transform applied to the input.
        conf: Minimum class score.
        iou: NMS IoU threshold.
        max_det: Maximum number of boxes returned.

    Returns:
        Boxes (Nx4, x0 y0 x1 y1), scores (N) and class ids (N), highest score first.
    """
    pred = np.asarray(output, dtype=np.float32)[0].T
    class_scores = pred[:, 4:]
    cls = class_scores.argmax(axis=1)
    score = class_scores[np.arange(len(cls)), cls]
    mask = score > conf
    xywh, score, cls = pred[mask, :4], score[mask], cls[mask]
    boxes = np.concatenate([xywh[:, :2] - xywh[:, 2:] / 2, xywh[:, :2] + xywh[:, 2:] / 2], axis=1)
    top = np.argsort(-score, kind="stable")[:MAX_NMS_CANDIDATES]
    boxes, score, cls = boxes[top], score[top], cls[top]
    keep = nms(boxes + cls[:, None] * CLASS_OFFSET, score, iou)[:max_det]
    boxes, score, cls = boxes[keep], score[keep], cls[keep]
    boxes[:, [0, 2]] = np.clip((boxes[:, [0, 2]] - geometry.pad_x) / geometry.gain, 0, geometry.width)
    boxes[:, [1, 3]] = np.clip((boxes[:, [1, 3]] - geometry.pad_y) / geometry.gain, 0, geometry.height)
    return boxes, score, cls


class OnnxYolo:
    """An ultralytics YOLO detection model exported to ONNX, run on the CPU."""

    def __init__(self, path: Path, conf: float = 0.25, iou: float = 0.7, max_det: int = 300):
        """Load the model.

        Args:
            path: The ``.onnx`` file.
            conf: Minimum class score of a returned box.
            iou: NMS IoU threshold.
            max_det: Maximum number of boxes per image.
        """
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        meta = self.session.get_modelmeta().custom_metadata_map
        shape = self.session.get_inputs()[0].shape
        self.imgsz = int(ast.literal_eval(meta["imgsz"])[0]) if "imgsz" in meta else int(shape[-1])
        n_classes = int(self.session.get_outputs()[0].shape[1]) - 4
        names = ast.literal_eval(meta["names"]) if "names" in meta else {}
        self.names = [str(names.get(i, i)) for i in range(n_classes)]
        self.conf, self.iou, self.max_det = conf, iou, max_det

    def predict(self, img: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Detect objects on one RGB image.

        Args:
            img: HxWx3 uint8 RGB image.

        Returns:
            Boxes (Nx4, x0 y0 x1 y1 in pixels), scores and class ids.
        """
        padded, geometry = letterbox(img, self.imgsz)
        blob = (padded.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        output = self.session.run(None, {self.input_name: np.ascontiguousarray(blob)})[0]
        return decode(output, geometry, self.conf, self.iou, self.max_det)
