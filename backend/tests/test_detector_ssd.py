"""Unit tests for the SSD decoder and the model-preprocessing contract."""

from __future__ import annotations

import numpy as np
import pytest

from openinspect.vision.detectors import create_detector
from openinspect.vision.detectors_ssd import (
    SsdConfig,
    SsdDetector,
    build_anchors,
    nms,
    raw_prediction_count,
)
from openinspect.vision.engine import Preprocessor
from openinspect.vision.loader import ModelMetadata, PreprocessSpec, TensorSpec


def _metadata(shape: list, dtype: str = "tensor(float)", outputs: list | None = None) -> ModelMetadata:
    return ModelMetadata(
        id="m",
        name="m",
        path="m",
        size_bytes=1,
        sha256="0",
        inputs=[TensorSpec("input", shape, dtype)],
        outputs=outputs
        or [TensorSpec("detection_boxes", [1, 100, 4], "tensor(float)")],
        producer="onnx",
        input_width=300,
        input_height=300,
        preprocessing=PreprocessSpec(layout="NHWC"),
    )


def test_anchor_builder_matches_tf_config_grid() -> None:
    anchors = build_anchors(SsdConfig())
    assert anchors.shape == (3192, 4)
    assert set(build_anchors(SsdConfig()).dtype.name for _ in [0]) == {"float32"}


def test_anchor_builder_six_map_grid_totals_three_thousand() -> None:
    anchors = build_anchors(SsdConfig(grids=(19, 10, 5, 3, 2, 1), boxes_per_cell=(6, 6, 6, 6, 6, 6)))
    assert anchors.shape[0] == 3000


def test_anchor_builder_supports_extra_coarse_map() -> None:
    anchors = build_anchors(SsdConfig(grids=(8, 19, 10, 5, 3, 2, 1), boxes_per_cell=(6, 6, 6, 6, 6, 6, 6)))
    assert anchors.shape[0] == 3384


def test_nms_keeps_best_and_disjoint_boxes() -> None:
    boxes = np.array([[0.1, 0.1, 0.5, 0.5], [0.11, 0.11, 0.49, 0.49], [0.6, 0.6, 0.9, 0.9]], dtype=np.float32)
    scores = np.array([0.9, 0.8, 0.7], dtype=np.float32)
    assert nms(boxes, scores, 0.5, 10) == [0, 2]
    assert nms(np.zeros((0, 4), np.float32), np.zeros((0,), np.float32), 0.5, 10) == []


def test_raw_predictor_export_with_wrong_grid_is_rejected() -> None:
    meta = _metadata(
        [1, 3, 300, 300],
        outputs=[TensorSpec("BoxPredictor_0/BoxEncodingPredictor/BiasAdd:0", [1, 12, 19, 19], "tensor(float)")],
    )
    assert raw_prediction_count(meta) == 4332
    with pytest.raises(ValueError, match="raw-predictor SSD export rejected"):
        create_detector(meta)


def test_unsupported_signature_is_rejected() -> None:
    meta = _metadata([1, 3, 300, 300], outputs=[TensorSpec("logits", [1, 10], "tensor(float)")])
    with pytest.raises(ValueError, match="unsupported model output signature"):
        create_detector(meta)


def test_postprocessed_export_decodes_boxes_and_scores() -> None:
    meta = _metadata([1, 300, 300, 3], outputs=[
        TensorSpec("detection_boxes", [1, 3, 4], "tensor(float)"),
        TensorSpec("detection_scores", [1, 3], "tensor(float)"),
        TensorSpec("detection_classes", [1, 3], "tensor(float)"),
    ])
    detector = SsdDetector(meta, SsdConfig(score_threshold=0.5))
    outputs = {
        # TF order: ymin, xmin, ymax, xmax
        "detection_boxes": np.array([[[0.1, 0.2, 0.5, 0.6], [0.0, 0.0, 1.0, 1.0], [0.3, 0.3, 0.4, 0.4]]], np.float32),
        "detection_scores": np.array([[0.9, 0.3, 0.8]], np.float32),
        "detection_classes": np.array([[18.0, 1.0, 3.0]], np.float32),  # 18 = dog, 3 = car
    }
    detections = detector.postprocess(outputs, 640, 480)
    assert [d.label for d in detections] == ["dog", "car"]
    assert detections[0].bbox.as_list() == [0.2, 0.1, 0.6, 0.5]
    assert 0.0 <= detections[0].score <= 1.0


def test_preprocessor_float_nchw_normalises_to_minus_one_one() -> None:
    meta = ModelMetadata(
        id="m",
        name="m",
        path="m",
        size_bytes=1,
        sha256="0",
        inputs=[TensorSpec("input", [1, 3, 300, 300], "tensor(float)")],
        outputs=[TensorSpec("detection_boxes", [1, 100, 4], "tensor(float)")],
        producer="onnx",
        input_width=300,
        input_height=300,
        preprocessing=PreprocessSpec(layout="NCHW", scale=1 / 127.5, mean=(1.0, 1.0, 1.0)),
    )
    tensor, ms = Preprocessor(meta).run(np.full((480, 640, 3), 255, np.uint8))
    assert tensor.shape == (1, 3, 300, 300)
    assert tensor.dtype == np.float32
    # x = p * (1/127.5) - 1  ->  255 becomes 1.0, 0 becomes -1.0 (TF 8-bit contract)
    assert float(tensor.max()) == pytest.approx(1.0)
    assert float(tensor.min()) == pytest.approx(1.0)
    assert ms >= 0


def test_preprocessor_uint8_nhwc_feeds_raw_pixels() -> None:
    meta = ModelMetadata(
        id="m",
        name="m",
        path="m",
        size_bytes=1,
        sha256="0",
        inputs=[TensorSpec("input", [1, 300, 300, 3], "tensor(uint8)")],
        outputs=[TensorSpec("detection_boxes", [1, 100, 4], "tensor(float)")],
        producer="onnx",
        input_width=300,
        input_height=300,
        preprocessing=PreprocessSpec(layout="NHWC", dtype="uint8"),
    )
    frame = np.zeros((240, 320, 3), np.uint8)
    frame[..., 2] = 255  # red in BGR
    tensor, _ = Preprocessor(meta).run(frame)
    assert tensor.shape == (1, 300, 300, 3)
    assert tensor.dtype == np.uint8
    assert int(tensor[0, 0, 0, 0]) == 255  # R channel first after BGR->RGB


