"""Detector adapters — the only model-specific code in the vision engine.

Everything the business layer sees is ``DetectorAdapter``:
``id``, ``kind``, ``info()`` and ``postprocess(outputs, w, h) -> list[Detection]``.
Adding a new detector family means adding a decoding module and a branch in
``create_detector``; no pipeline or API code changes.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np

from .detectors_ssd import SsdConfig, SsdDetector, anchor_grid_summary, raw_prediction_count
from .loader import ModelMetadata
from .types import DetectorInfo, Detection


class DetectorAdapter(Protocol):
    id: str
    kind: str

    def info(self) -> DetectorInfo: ...

    def postprocess(self, outputs: dict[str, np.ndarray], orig_w: int, orig_h: int) -> list[Detection]: ...


class SsdAdapter:
    """Adapter around :class:`SsdDetector` exposing the business contract."""

    def __init__(self, metadata: ModelMetadata, config: SsdConfig | None = None) -> None:
        self._impl = SsdDetector(metadata, config)
        self.id = f"{metadata.id}::{self._impl.id}"
        self.kind = "model_inference"
        self._metadata = metadata

    def info(self) -> DetectorInfo:
        return DetectorInfo(
            id=self.id,
            name=self._metadata.name,
            kind="model_inference",
            model_id=self._metadata.id,
            backend="onnxruntime",
            input_size=self._impl.input_size,
            classes=self._impl.classes,
        )

    def postprocess(self, outputs: dict[str, np.ndarray], orig_w: int, orig_h: int) -> list[Detection]:
        return self._impl.postprocess(outputs, orig_w, orig_h)


def create_detector(metadata: ModelMetadata) -> DetectorAdapter:
    """Map a model signature to an adapter. Raises for unsupported models.

    Validation happens before the model becomes active, so an incompatible
    export never reaches the pipeline.
    """
    outputs = [o.name.lower() for o in metadata.outputs]
    if any("detection_boxes" in n for n in outputs):
        return SsdAdapter(metadata)
    if any("boxencodingpredictor" in n for n in outputs):
        predicted = raw_prediction_count(metadata)
        expected, per_cell = anchor_grid_summary(SsdConfig())
        if predicted is not None and predicted != expected:
            raise ValueError(
                f"raw-predictor SSD export rejected: {predicted} predictions vs the supported "
                f"SSDLite anchor grid of {expected} ({per_cell}). Provide a post-processed export "
                "(detection_boxes / detection_scores / detection_classes outputs) or a matching "
                "anchor configuration."
            )
        return SsdAdapter(metadata)
    raise ValueError(
        "unsupported model output signature — supported families: SSD/SSDLite exports from the "
        "TensorFlow Object Detection API"
    )
