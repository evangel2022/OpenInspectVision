"""OIV-010 regression tests: preview scaling (M1), transport logging (M2) and
adaptive pacing (M4).
"""

from __future__ import annotations

import base64
import logging
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

import openinspect.vision_runtime as vision_runtime
from openinspect.vision.pipeline import (
    MIN_TARGET_FPS,
    PREVIEW_MAX_EDGE,
    VideoPipeline,
    _preview_frame,
    draw_detections,
    plan_preview_size,
)
from openinspect.vision.types import BBox, Detection

#: Real OIV-008 media is git-ignored and never ships; tests fall back to synthetic
#: content when it is absent so the suite stays self-contained.
REAL_MEDIA = Path(r"E:\AI-Robot\OpenInspectVision\artifacts\real-world-validation\media")

# --------------------------------------------------------------------------- #
# M1: preview scaling
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [
        (1280, 720, (1280, 720)),      # below the budget: untouched
        (1920, 1080, (1920, 1080)),    # exactly at the budget: untouched
        (3840, 2160, (1920, 1080)),    # 4K -> half size, 16:9 preserved
        (4000, 3000, (1920, 1440)),    # 4:3 image -> 4:3 preserved
        (8192, 1024, (1920, 240)),     # extreme aspect ratio
        (640, 480, (640, 480)),        # never upscale
        (1080, 1920, (1080, 1920)),    # portrait: longest edge governs
    ],
)
def test_plan_preview_size_preserves_aspect_and_never_upscales(width, height, expected):
    assert plan_preview_size(width, height) == expected


def test_plan_preview_size_respects_custom_budget():
    assert plan_preview_size(4000, 3000, max_edge=1000) == (1000, 750)


@pytest.mark.parametrize(
    ("width", "height"),
    [(640, 480), (1280, 720), (1920, 1080), (3840, 2160), (4000, 3000), (1000, 1000)],
)
def test_preview_aspect_ratio_matches_source(width, height):
    frame = np.zeros((height, width, 3), np.uint8)
    preview = _preview_frame(frame)
    ph, pw = preview.shape[:2]
    assert max(pw, ph) <= PREVIEW_MAX_EDGE
    # aspect ratio preserved within rounding of one pixel
    assert abs((pw / ph) - (width / height)) < 0.02


def test_preview_never_upscales_a_small_frame():
    small = np.zeros((240, 320, 3), np.uint8)
    assert _preview_frame(small).shape == small.shape


def test_detection_boxes_stay_aligned_after_preview_scaling():
    """Boxes are normalised, so scaling the frame must not shift them.

    A box drawn on the preview must land on the same *relative* position as on
    the original frame - that is what keeps overlays correct without remapping.
    """
    width, height = 3840, 2160
    frame = np.zeros((height, width, 3), np.uint8)
    det = Detection(class_id=1, label="person", score=0.9, bbox=BBox(0.25, 0.30, 0.50, 0.80))

    original = draw_detections(frame, [det])
    preview = _preview_frame(frame)
    scaled = draw_detections(preview, [det])
    pw, ph = preview.shape[1], preview.shape[0]

    # the painted rectangle in each image must cover the same normalised region
    def painted_bounds(img: np.ndarray) -> tuple[int, int, int, int]:
        mask = img.any(axis=2)
        ys, xs = np.nonzero(mask)
        assert len(xs) > 0
        return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())

    ox1, oy1, ox2, oy2 = painted_bounds(original)
    sx1, sy1, sx2, sy2 = painted_bounds(scaled)
    assert ox1 / width == pytest.approx(sx1 / pw, abs=0.01)
    assert oy1 / height == pytest.approx(sy1 / ph, abs=0.01)
    assert ox2 / width == pytest.approx(sx2 / pw, abs=0.02)
    assert oy2 / height == pytest.approx(sy2 / ph, abs=0.02)


def _natural_frame(width: int, height: int, seed: int = 3) -> np.ndarray:
    """A photographic-ish frame (gradients + shapes + mild grain).

    Pure random noise is the theoretical worst case for JPEG and would be a
    misleading (and unrealistic) input for a transport-budget assertion, so the
    fixture mimics real imagery instead: smooth structure with light grain.
    """
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.stack(
        [
            (xx / width) * 180 + 40,
            (yy / height) * 150 + 50,
            ((xx + yy) / (width + height)) * 160 + 40,
        ],
        axis=2,
    )
    for _ in range(6):
        cx, cy = rng.integers(0, width), rng.integers(0, height)
        r = int(rng.integers(width // 12, width // 5))
        cv2.circle(base, (int(cx), int(cy)), r, tuple(float(v) for v in rng.integers(0, 255, 3)), -1)
    grain = rng.normal(0, 6, (height, width, 3)).astype(np.float32)
    return np.clip(base + grain, 0, 255).astype(np.uint8)


def test_preview_of_4k_frame_fits_the_transport_budget():
    """The whole point of M1: a 4K preview must encode under MAX_JPEG_B64."""
    frame = _natural_frame(3840, 2160)
    preview = _preview_frame(frame)
    ok, buf = cv2.imencode(".jpg", preview, [int(cv2.IMWRITE_JPEG_QUALITY), 50])
    assert ok
    chars = len(base64.b64encode(buf.tobytes()))
    assert chars <= vision_runtime.MAX_JPEG_B64, f"4K preview produced {chars} chars"


def test_preview_of_4000x3000_image_fits_through_the_fallback_ladder():
    """A 4:3 4000x3000 frame must always produce a transportable preview.

    On real photographic content the 1920 budget is not sufficient for this
    aspect ratio (measured: ~353k base64 chars), so the encode ladder has to step
    down until the preview fits - it must never simply discard the image.
    """
    real_image = REAL_MEDIA / "C_pedestrian_crossing.JPG"
    frame = cv2.imread(str(real_image), cv2.IMREAD_COLOR) if real_image.is_file() else _natural_frame(4000, 3000, seed=9)
    assert frame is not None and frame.shape[:2] == (3000, 4000)

    pipe = _pipeline(annotate=True)  # the preview path needs a real encoder
    _annotated, jpeg, _mime, pw, ph, scaled = pipe._encode_preview(frame, [])
    assert jpeg, "the preview ladder must produce a transportable frame"
    assert len(jpeg) <= vision_runtime.MAX_JPEG_B64
    assert scaled is True
    assert max(pw, ph) <= PREVIEW_MAX_EDGE  # never larger than the entry budget
    assert abs((pw / ph) - (4000 / 3000)) < 0.02  # aspect ratio preserved


# --------------------------------------------------------------------------- #
# M2: transport budget logging
# --------------------------------------------------------------------------- #
class _Runtime:
    """Bare VisionRuntime instance without booting the real engine."""

    def __init__(self) -> None:
        self._last_transport_warn = 0.0
        self._transport_dropped_frames = 0

    # bind the real implementation so the tests exercise production behaviour
    _log_transport_overflow = vision_runtime.VisionRuntime._log_transport_overflow


def _to_wire(payload: dict) -> dict:
    return vision_runtime.VisionRuntime._to_wire(_Runtime(), payload)


def _wire_fn(monkeypatch):  # noqa: ANN001, ANN202
    runtime = _Runtime()
    return lambda payload: vision_runtime.VisionRuntime._to_wire(runtime, payload), runtime


def test_frame_below_the_limit_is_kept_and_not_logged(caplog):
    fn, _ = _wire_fn(None)
    payload = {"frameJpeg": "A" * 1000, "frameId": 3, "previewWidth": 640, "previewHeight": 480}
    with caplog.at_level(logging.WARNING):
        wire = fn(payload)
    assert wire["frameJpeg"] == "A" * 1000
    assert "imageDropped" not in wire
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_frame_exactly_at_the_limit_is_kept(caplog):
    fn, _ = _wire_fn(None)
    payload = {"frameJpeg": "A" * vision_runtime.MAX_JPEG_B64, "frameId": 4, "previewWidth": 1920, "previewHeight": 1080}
    with caplog.at_level(logging.WARNING):
        wire = fn(payload)
    assert wire["frameJpeg"] is not None
    assert "imageDropped" not in wire
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_oversized_frame_is_dropped_with_a_reason_and_a_warning(caplog):
    fn, runtime = _wire_fn(None)
    payload = {
        "frameJpeg": "A" * (vision_runtime.MAX_JPEG_B64 + 1),
        "frameId": 12,
        "previewWidth": 3840,
        "previewHeight": 2160,
        "detections": [{"label": "car", "score": 0.9}],
    }
    with caplog.at_level(logging.WARNING):
        wire = fn(payload)
    assert wire["frameJpeg"] is None
    assert wire["imageDropped"] is True
    assert wire["imageDroppedReason"] == "preview_exceeds_transport_budget"
    # detections are still delivered - the frame is dropped, the data is not
    assert wire["detections"] == [{"label": "car", "score": 0.9}]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    record = warnings[0]
    assert getattr(record, "error_code", None) == "preview_transport_overflow"
    assert getattr(record, "limit_kind", None) == "base64_chars"
    assert getattr(record, "limit", None) == vision_runtime.MAX_JPEG_B64
    assert getattr(record, "frame_id", None) == 12
    assert runtime._transport_dropped_frames == 1


def test_overflow_warnings_are_rate_limited(caplog):
    fn, runtime = _wire_fn(None)
    oversized = {"frameJpeg": "A" * (vision_runtime.MAX_JPEG_B64 + 10), "frameId": 1}
    with caplog.at_level(logging.WARNING):
        for frame_id in range(50):
            fn({**oversized, "frameId": frame_id})
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1, "50 consecutive overflows must not produce 50 log lines"
    assert runtime._transport_dropped_frames == 50

    # once the interval has elapsed, a fresh warning is allowed
    runtime._last_transport_warn -= vision_runtime.TRANSPORT_WARN_INTERVAL_S + 1
    with caplog.at_level(logging.WARNING):
        fn({**oversized, "frameId": 99})
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 2


def test_successful_transport_resets_the_dropped_counter():
    fn, runtime = _wire_fn(None)
    fn({"frameJpeg": "A" * (vision_runtime.MAX_JPEG_B64 + 10), "frameId": 1})
    assert runtime._transport_dropped_frames == 1
    fn({"frameJpeg": "A" * 100, "frameId": 2})
    assert runtime._transport_dropped_frames == 0


def test_frame_without_image_is_untouched():
    fn, _ = _wire_fn(None)
    wire = fn({"frameId": 1, "metrics": {}})
    assert "frameJpeg" not in wire
    assert "imageDropped" not in wire


def test_logging_never_contains_image_payload_content(caplog):
    fn, _ = _wire_fn(None)
    secret = "B" * (vision_runtime.MAX_JPEG_B64 + 5)
    with caplog.at_level(logging.WARNING):
        fn({"frameJpeg": secret, "frameId": 5})
    for record in caplog.records:
        assert secret[:64] not in record.getMessage()


# --------------------------------------------------------------------------- #
# M4: adaptive pacing
# --------------------------------------------------------------------------- #
class _Engine:
    """Stub engine: no real inference, keeps the pipeline wiring honest."""

    is_loaded = True

    def run(self, frame, frame_id=0):  # noqa: ANN001, ANN201
        from openinspect.vision.engine import InferenceResult

        return InferenceResult(
            ok=True,
            detections=[],
            inference_ms=1.0,
            preprocessing_ms=0.1,
            postprocessing_ms=0.1,
            provenance="model_inference",
            model_id="stub",
            backend="cpu",
        )

    def unload(self) -> None:
        return None


def _pipeline(**kwargs) -> VideoPipeline:
    options = {"target_fps": 20.0, "publish": lambda *a, **k: None, "annotate": False}
    options.update(kwargs)
    return VideoPipeline(_Engine(), **options)


def test_pacing_is_at_target_rate_when_the_queue_is_empty():
    pipe = _pipeline(target_fps=20.0)
    assert pipe._pacing_interval() == pytest.approx(1.0 / 20.0)
    assert pipe._pacing_fps == pytest.approx(20.0)


def test_pacing_slows_down_as_the_queue_fills():
    pipe = _pipeline(target_fps=20.0)
    capacity = pipe.queue_capacity
    rates = []
    for depth in range(capacity + 1):
        # fill the queue to `depth`
        pipe.queue = __import__("queue").Queue(maxsize=capacity)
        for _ in range(depth):
            pipe.queue.put_nowait(None)
        interval = pipe._pacing_interval()
        rates.append(1.0 / interval if interval else float("inf"))
    assert rates[0] == pytest.approx(20.0)
    assert rates[-1] == pytest.approx(MIN_TARGET_FPS)
    # monotonic: never faster as congestion grows
    assert all(a >= b - 1e-9 for a, b in zip(rates, rates[1:]))


def test_pacing_never_exceeds_the_configured_target():
    pipe = _pipeline(target_fps=20.0)
    for _ in range(20):
        interval = pipe._pacing_interval()
        assert 1.0 / interval <= pipe.target_fps + 1e-9


def test_pacing_never_goes_below_the_floor():
    pipe = _pipeline(target_fps=20.0, min_fps=MIN_TARGET_FPS)
    capacity = pipe.queue_capacity
    pipe.queue = __import__("queue").Queue(maxsize=capacity)
    for _ in range(capacity):
        pipe.queue.put_nowait(None)
    assert pipe._pacing_interval() <= 1.0 / pipe.min_fps + 1e-9


def test_min_fps_is_clamped_to_the_target():
    pipe = _pipeline(target_fps=10.0, min_fps=50.0)
    assert pipe.min_fps <= pipe.target_fps


def test_queue_stays_bounded_under_a_slow_consumer(tmp_path: Path):
    """End-to-end proof that the bounded queue + pacing never grow unbounded."""
    clip = tmp_path / "clip.mp4"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (320, 240))
    for i in range(120):
        writer.write(np.full((240, 320, 3), i * 2 % 255, np.uint8))
    writer.release()

    pipe = _pipeline(target_fps=20.0)
    cap = cv2.VideoCapture(str(clip))
    pipe.start(cap, "src", "stub", "cpu")
    depths = []
    deadline = time.time() + 30
    while time.time() < deadline and pipe.stats.state in ("running", "paused", "idle"):
        depths.append(pipe.queue.qsize())
        time.sleep(0.05)
    pipe.stop()

    assert max(depths) <= pipe.queue_capacity
    assert pipe.stats.queue_max_depth <= pipe.queue_capacity


@pytest.mark.parametrize("target", [0.0, -5.0])
def test_non_positive_target_falls_back_to_the_documented_default(target):
    pipe = _pipeline(target_fps=target)
    assert pipe.target_fps == 20.0
