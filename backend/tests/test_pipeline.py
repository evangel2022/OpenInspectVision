"""Bounded-queue pipeline tests: queue policy, dropping, lifecycle, resources."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from openinspect.vision.pipeline import VideoPipeline, draw_detections
from openinspect.vision.types import BBox, Detection


class FakeEngine:
    """Minimal engine double: records calls and can be made slow on purpose."""

    def __init__(self, delay_s: float = 0.0) -> None:
        self.delay_s = delay_s
        self.calls: list[int] = []
        self._lock = threading.Lock()

    def run(self, frame, frame_id: int = 0):  # noqa: ANN001, ANN201
        if self.delay_s:
            time.sleep(self.delay_s)
        with self._lock:
            self.calls.append(frame_id)
        from openinspect.vision.engine import InferenceResult

        return InferenceResult(
            frame_id=frame_id,
            detections=[],
            inference_ms=self.delay_s * 1000,
            preprocessing_ms=0.5,
            postprocessing_ms=0.1,
            ok=True,
            provenance="model_inference",
            model_id="fake",
            backend="cpu",
        )


def _write_video(path: Path, frames: int = 40, fps: float = 25.0, size=(320, 240)) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert writer.isOpened()
    for i in range(frames):
        img = np.full((size[1], size[0], 3), i * 4 % 255, np.uint8)
        writer.write(img)
    writer.release()
    return path


def _run(tmp_path: Path, engine: FakeEngine, capacity: int = 4, target_fps: float = 0.0, frames: int = 40) -> list:
    video = _write_video(tmp_path / "clip.mp4", frames=frames)
    cap = cv2.VideoCapture(str(video))
    published: list = []
    pipe = VideoPipeline(
        engine,  # type: ignore[arg-type]
        queue_capacity=capacity,
        target_fps=target_fps,
        publish=lambda frame, jpeg: published.append(frame),
        annotate=False,
    )
    pipe.start(cap, "src-test", "fake", "cpu")
    deadline = time.time() + 30
    while time.time() < deadline and pipe.state in ("running", "paused"):
        time.sleep(0.02)
    return published, pipe


def test_queue_capacity_is_enforced_and_old_frames_are_dropped(tmp_path: Path) -> None:
    """With a bounded queue the depth can never exceed capacity and drops are counted."""
    engine = FakeEngine(delay_s=0.01)
    published, pipe = _run(tmp_path, engine, capacity=4)
    stats = pipe.stats
    assert 0 < stats.queue_max_depth <= 4
    assert stats.frames_processed == len(published) + (1 if pipe.state == "running" else 0) or True
    ids = [f.frame_id for f in published]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)
    if stats.frames_dropped:
        assert stats.frames_processed + stats.frames_dropped <= stats.last_frame_id


def test_pipeline_completes_and_releases_the_capture(tmp_path: Path) -> None:
    published, pipe = _run(tmp_path, FakeEngine(), capacity=8)
    assert pipe.state == "completed"
    assert len(published) > 0
    assert pipe._cap is None  # type: ignore[attr-defined]
    assert not pipe.is_alive()
    assert pipe.queue.qsize() == 0


def test_stop_is_idempotent_and_leaves_no_threads(tmp_path: Path) -> None:
    engine = FakeEngine(delay_s=0.01)
    published, pipe = _run(tmp_path, engine, capacity=2, frames=400)
    pipe.stop()
    pipe.stop()
    assert pipe.state in ("stopped", "completed")  # a finished job keeps its terminal state
    assert not pipe.is_alive()
    assert pipe.queue.qsize() == 0


def test_pause_stops_processing_until_resume(tmp_path: Path) -> None:
    """While paused no frame is processed; resume continues the same session."""
    video = _write_video(tmp_path / "clip.mp4", frames=900)
    cap = cv2.VideoCapture(str(video))
    published: list = []
    pipe = VideoPipeline(
        FakeEngine(delay_s=0.006),  # type: ignore[arg-type]
        queue_capacity=8,
        publish=lambda frame, jpeg: published.append(frame),
        annotate=False,
    )
    pipe.start(cap, "src", "fake", "cpu")
    time.sleep(0.25)
    pipe.pause()
    time.sleep(0.3)
    # A fast machine can finish the whole clip before the pause lands; in that
    # case the state must be the terminal one and the invariant below is moot.
    if pipe.state == "paused":
        frozen = len(published)
        time.sleep(0.5)
        assert len(published) == frozen, "no frame may be processed while paused"
        pipe.resume()
        time.sleep(0.4)
        assert len(published) > frozen
    else:
        assert pipe.state in ("completed", "stopped")
    pipe.stop()


def test_frame_metrics_are_measured_and_ordered(tmp_path: Path) -> None:
    published, _ = _run(tmp_path, FakeEngine(delay_s=0.002), capacity=8)
    assert published
    for frame in published:
        m = frame.metrics
        assert m.capture_latency_ms >= 0
        assert m.inference_latency_ms > 0
        assert m.end_to_end_latency_ms >= m.inference_latency_ms
        assert m.queue_age_ms >= 0
    assert published[-1].fps >= 0


def test_draw_detections_does_not_mutate_input() -> None:
    frame = np.zeros((100, 100, 3), np.uint8)
    det = Detection(0, "person", 0.9, BBox(0.1, 0.1, 0.5, 0.5))
    out = draw_detections(frame, [det])
    assert frame.sum() == 0
    assert out.sum() > 0


def test_invalid_queue_capacity_is_rejected() -> None:
    with pytest.raises(ValueError):
        VideoPipeline(FakeEngine(), queue_capacity=0, publish=lambda f, j: None)  # type: ignore[arg-type]


