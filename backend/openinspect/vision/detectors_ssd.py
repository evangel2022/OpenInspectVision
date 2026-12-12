"""SSD-family detector decoding for TF Object Detection API ONNX exports.

Two output styles are supported (auto-detected from the ONNX signature):

1. ``postprocessed`` — ``detection_boxes [1,N,4]`` (normalised ymin,xmin,ymax,xmax),
   ``detection_classes [1,N]``, ``detection_scores [1,N]`` maybe
   ``num_detections [1]``. Requires only sorting/thresholding/NMS.
2. ``raw_predictors`` — ``BoxPredictor_i/BoxEncodingPredictor`` +
   ``ClassPredictor`` feature maps that need anchor decoding + NMS. This is the
   style of the bundled SSDLite MobileNetV2 export.

Only decoding / NMS is implemented here. No model architecture or training code
is copied from any third-party project; the anchor specification follows the
published TF Object Detection configuration (documented inline).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from .labels import label_for
from .loader import ModelMetadata
from .types import BBox, Detection

log = logging.getLogger(__name__)

MAX_DETECTIONS = 100

# Feature maps of the bundled SSDLite MobileNetV2 export, from its ONNX
# signature: 8, 19, 10, 5, 3, 2, 1.
DEFAULT_GRIDS: tuple[int, ...] = (8, 19, 10, 5, 3, 2, 1)
# Boxes per cell. Layer 0 uses the reduced TF-OD first layer (3 boxes with the
# fixed (0.1, 1) box); every later layer uses one box per aspect ratio plus one
# interpolated-scale box (5 + 1 = 6).
DEFAULT_BOXES_PER_CELL: tuple[int, ...] = (3, 6, 6, 6, 6, 6, 6)
DEFAULT_ASPECT_RATIOS: tuple[float, ...] = (1.0, 2.0, 0.5, 3.0, 1.0 / 3.0)


@dataclass(frozen=True)
class SsdConfig:
    score_threshold: float = 0.45
    iou_threshold: float = 0.50
    max_detections: int = MAX_DETECTIONS
    box_coder_variances: tuple[float, float, float, float] = (1.0, 1.0, 10.0, 10.0)
    grids: tuple[int, ...] = DEFAULT_GRIDS
    boxes_per_cell: tuple[int, ...] = DEFAULT_BOXES_PER_CELL
    aspect_ratios: tuple[float, ...] = DEFAULT_ASPECT_RATIOS
    min_scale: float = 0.2
    max_scale: float = 0.95


@dataclass
class SsdOutputMode:
    style: str  # "postprocessed" | "raw_predictors"
    boxes_key: Optional[str] = None
    scores_key: Optional[str] = None
    classes_key: Optional[str] = None
    num_key: Optional[str] = None


def detect_output_mode(metadata: ModelMetadata) -> SsdOutputMode:
    names = [o.name for o in metadata.outputs]
    lowered = [n.lower() for n in names]
    boxes = names[lowered.index("detection_boxes:0")] if "detection_boxes:0" in lowered else next(
        (n for n, low in zip(names, lowered) if "detection_boxes" in low), None
    )
    scores = next((n for n, low in zip(names, lowered) if "detection_scores" in low), None)
    classes = next((n for n, low in zip(names, lowered) if "detection_classes" in low), None)
    num = next((n for n, low in zip(names, lowered) if "num_detections" in low), None)
    if boxes and scores:
        return SsdOutputMode("postprocessed", boxes, scores, classes, num)
    if any("boxencodingpredictor" in low for low in lowered) and any("classpredictor" in low for low in lowered):
        return SsdOutputMode("raw_predictors")
    raise ValueError(
        "unsupported SSD output signature: " + ", ".join(f"{o.name}{o.shape}" for o in metadata.outputs[:6])
    )


# --------------------------------------------------------------------- anchors
def build_anchors(config: SsdConfig) -> np.ndarray:
    """Normalised SSD anchors as ``(N, 4)`` = ``cx, cy, w, h`` in the order the
    model emits predictions (feature map by feature map, cell-major).

    Scales follow TF Object Detection ``create_ssd_anchors``:
    ``s_k = min_scale + (max_scale - min_scale) * k / (L - 1)`` for every layer
    except the first, which is followed by the interpolated
    ``sqrt(s_k * s_{k+1})`` in later layers.
    """
    grids = config.grids
    num_layers = len(grids)
    scales = [
        config.min_scale + (config.max_scale - config.min_scale) * k / max(num_layers - 1, 1)
        for k in range(num_layers)
    ] + [1.0]

    rows: list[np.ndarray] = []
    for k, grid in enumerate(grids):
        boxes = config.boxes_per_cell[k]
        if k == 0 and boxes == 3:
            sizes = [
                (0.1, 1.0),  # fixed small square
                (scales[0], 2.0),
                (scales[0], 0.5),
            ]
        else:
            sizes = [(scales[k], ar) for ar in config.aspect_ratios]
            if boxes > len(sizes):  # interpolated-scale square box
                sizes.append((float(np.sqrt(scales[k] * scales[k + 1])), 1.0))
        y, x = np.mgrid[0:grid, 0:grid]
        cx = ((x + 0.5) / grid).ravel()
        cy = ((y + 0.5) / grid).ravel()
        for scale, ar in sizes:
            width = float(scale) * float(np.sqrt(ar))
            height = float(scale) / float(np.sqrt(ar))
            rows.append(np.stack([cx, cy, np.full_like(cx, width), np.full_like(cx, height)], axis=1))
    return np.concatenate(rows, axis=0).astype(np.float32)


def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if a.size == 0 or b.size == 0:
        return np.zeros((a.shape[0], b.shape[0]), dtype=np.float32)
    area_a = np.clip(a[:, 2] - a[:, 0], 0, None) * np.clip(a[:, 3] - a[:, 1], 0, None)
    area_b = np.clip(b[:, 2] - b[:, 0], 0, None) * np.clip(b[:, 3] - b[:, 1], 0, None)
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[..., 0] * wh[..., 1]
    union = area_a[:, None] + area_b[None, :] - inter
    return inter / np.maximum(union, 1e-9)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float, max_out: int) -> list[int]:
    """Greedy non-maximum suppression; returns kept indices sorted by score."""
    if boxes.size == 0:
        return []
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0 and len(keep) < max_out:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        ious = _iou_matrix(boxes[i][None, :], boxes[order[1:]])[0]
        order = order[1:][ious <= iou_threshold]
    return keep


# -------------------------------------------------------------------- detector
class SsdDetector:
    id = "ssd-mobilenet"
    kind = "model_inference"

    def __init__(self, metadata: ModelMetadata, config: Optional[SsdConfig] = None) -> None:
        self.metadata = metadata
        self.config = config or SsdConfig()
        self.mode = detect_output_mode(metadata)
        self._anchors: Optional[np.ndarray] = None
        self.classes: list[str] = [label_for(i) for i in range(91)]
        if self.mode.style == "raw_predictors":
            expected = self._expected_predictions()
            got = self._prediction_count()
            if expected != got:
                raise ValueError(
                    f"raw-predictor SSD export rejected: {got} predictions vs {expected} anchors "
                    f"for grids {self.config.grids} / boxes-per-cell {self.config.boxes_per_cell}"
                )

    # -------------------------------------------------------------- helpers
    @property
    def input_size(self) -> str:
        return f"{self.metadata.input_width}x{self.metadata.input_height}"

    def _box_map_names(self) -> list[str]:
        return sorted(o.name for o in self.metadata.outputs if "BoxEncodingPredictor" in o.name)

    def _class_map_names(self) -> list[str]:
        return sorted(o.name for o in self.metadata.outputs if "ClassPredictor" in o.name)

    def _prediction_count(self) -> Optional[int]:
        total = 0
        for out in self.metadata.outputs:
            if "BoxEncodingPredictor" not in out.name:
                continue
            shape = out.shape
            if len(shape) != 4 or not all(isinstance(v, int) for v in shape[1:]):
                return None
            total += shape[1] * shape[2] * shape[3]
        return total

    def _expected_predictions(self) -> int:
        return sum(g * g * b for g, b in zip(self.config.grids, self.config.boxes_per_cell))

    def _get_anchors(self) -> np.ndarray:
        if self._anchors is None:
            self._anchors = build_anchors(self.config)
        return self._anchors

    # --------------------------------------------------------------- decode
    def _decode_postprocessed(self, outputs: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        boxes = np.asarray(outputs[self.mode.boxes_key]).reshape(-1, 4)  # ymin, xmin, ymax, xmax
        scores = np.asarray(outputs[self.mode.scores_key]).reshape(-1).astype(np.float32)
        classes = (
            np.asarray(outputs[self.mode.classes_key]).reshape(-1).astype(np.int64)
            if self.mode.classes_key and self.mode.classes_key in outputs
            else np.ones_like(scores, dtype=np.int64)
        )
        if self.mode.num_key and self.mode.num_key in outputs:
            n = int(np.asarray(outputs[self.mode.num_key]).reshape(-1)[0])
            n = max(0, min(n, boxes.shape[0]))
            boxes, scores, classes = boxes[:n], scores[:n], classes[:n]
        xyxy = np.stack([boxes[:, 1], boxes[:, 0], boxes[:, 3], boxes[:, 2]], axis=1).astype(np.float32)
        return xyxy, scores, classes

    def _decode_raw(self, outputs: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        anchors = self._get_anchors()
        box_keys = self._box_map_names()
        class_keys = self._class_map_names()
        if len(box_keys) != len(self.config.grids) or len(class_keys) != len(self.config.grids):
            raise ValueError(
                f"expected {len(self.config.grids)} box/class maps, found {len(box_keys)}/{len(class_keys)}"
            )
        raw = np.concatenate([np.asarray(outputs[k]).reshape(-1, 4) for k in box_keys], axis=0)
        if raw.shape[0] != anchors.shape[0]:
            raise ValueError(f"{raw.shape[0]} predictions vs {anchors.shape[0]} anchors")

        var = np.asarray(self.config.box_coder_variances, dtype=np.float32)
        tx, ty = raw[:, 0] * var[0], raw[:, 1] * var[1]
        tw = np.clip(raw[:, 2] * var[2], -10.0, 10.0)
        th = np.clip(raw[:, 3] * var[3], -10.0, 10.0)
        cx = tx * anchors[:, 2] + anchors[:, 0]
        cy = ty * anchors[:, 3] + anchors[:, 1]
        w = np.exp(tw) * anchors[:, 2]
        h = np.exp(th) * anchors[:, 3]
        decoded = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1).astype(np.float32)

        per_cell: list[np.ndarray] = []
        for key, boxes_per_cell in zip(class_keys, self.config.boxes_per_cell):
            scores_map = np.asarray(outputs[key])[0]  # (C, H, W)
            channels, gh, gw = scores_map.shape
            if channels % boxes_per_cell:
                raise ValueError(f"class map {key}: {channels} channels not divisible by {boxes_per_cell} boxes")
            num_classes = channels // boxes_per_cell
            per_cell.append(
                scores_map.reshape(boxes_per_cell, num_classes, gh * gw)
                .transpose(2, 0, 1)
                .reshape(gh * gw * boxes_per_cell, num_classes)
            )
        prob = np.concatenate(per_cell, axis=0)[:, 1:]  # drop background channel 0
        classes = prob.argmax(axis=1).astype(np.int64) + 1
        confidence = prob.max(axis=1).astype(np.float32)
        return decoded, confidence, classes

    # --------------------------------------------------------------- public
    def postprocess(self, outputs: dict[str, np.ndarray], orig_w: int, orig_h: int) -> list[Detection]:
        del orig_w, orig_h  # boxes are normalised; the UI maps them onto the displayed frame
        if self.mode.style == "postprocessed":
            boxes, scores, classes = self._decode_postprocessed(outputs)
        else:
            boxes, scores, classes = self._decode_raw(outputs)

        keep = scores >= self.config.score_threshold
        boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
        boxes = np.clip(boxes, 0.0, 1.0)
        valid = (boxes[:, 2] - boxes[:, 0] > 1e-4) & (boxes[:, 3] - boxes[:, 1] > 1e-4)
        boxes, scores, classes = boxes[valid], scores[valid], classes[valid]

        kept: list[int] = []
        for cls in np.unique(classes):
            idx = np.nonzero(classes == cls)[0]
            kept.extend(int(idx[i]) for i in nms(boxes[idx], scores[idx], self.config.iou_threshold, self.config.max_detections))
        kept.sort(key=lambda i: float(scores[i]), reverse=True)
        kept = kept[: self.config.max_detections]

        detections: list[Detection] = []
        for i in kept:
            x1, y1, x2, y2 = (float(v) for v in boxes[i])
            detections.append(
                Detection(
                    class_id=int(classes[i]),
                    label=label_for(int(classes[i])),
                    score=float(scores[i]),
                    bbox=BBox(x1, y1, x2, y2).clamp(),
                )
            )
        return detections


def anchor_grid_summary(config: SsdConfig) -> tuple[int, list[int]]:
    """(total anchor count, boxes-per-cell per feature map) for a config."""
    anchors = build_anchors(config)
    return int(anchors.shape[0]), list(config.boxes_per_cell)


def raw_prediction_count(metadata: ModelMetadata) -> int | None:
    """Total anchor count implied by BoxEncodingPredictor output shapes."""
    total = 0
    found = False
    for out in metadata.outputs:
        if "boxencodingpredictor" not in out.name.lower():
            continue
        shape = out.shape
        if len(shape) != 4 or not all(isinstance(v, int) for v in shape[1:]):
            return None
        found = True
        total += shape[1] * shape[2] * shape[3]
    return total if found else None


__all__ = [
    "MAX_DETECTIONS",
    "SsdConfig",
    "SsdDetector",
    "SsdOutputMode",
    "anchor_grid_summary",
    "build_anchors",
    "detect_output_mode",
    "nms",
    "raw_prediction_count",
]
