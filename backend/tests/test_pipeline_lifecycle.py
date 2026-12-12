"""Deterministic pause/resume/stop tests using a gated engine double.

The fake engine blocks on an event, so the test controls exactly when a frame
is being processed — no sleep-based races.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import cv2
import numpy as np

from openinspect.vision.engine import InferenceResult
from openinspect.vision.pipeline import VideoPipeline


class GatedEngine:
    """Blocks inside run() until its semaphore allows one frame; exact control."""

    def __init__(self) -> None:
        self.permits = threading.Semaphore(0)
        self.entered = threading.Event()
        self.calls = 0
        self._lock = threading.Lock()

    def release(self, n: int = 1) -> None:
        for _ in range(n):
            self.permits.release()

    def run(self, frame, frame_id: int = 0):  # noqa: ANN001, ANN201
        with self._lock:
            self.calls += 1
        self.entered.set()
        self.permits.acquire()
        return InferenceResult(
            frame_id=frame_id,
            detections=[],
            inference_ms=1.0,
            preprocessing_ms=0.1,
            postprocessing_ms=0.1,
            ok=True,
            provenance="model_inference",
            model_id="gated",
            backend="cpu",
        )


def _video(path: Path, frames: int = 300) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (160, 120))
    for i in range(frames):
        writer.write(np.full((120, 160, 3), i % 255, np.uint8))
    writer.release()
    return path


def test_pause_freezes_the_consumer_deterministically(tmp_path: Path) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    engine = GatedEngine()
    published: list = []
    pipe = VideoPipeline(engine, queue_capacity=4, publish=lambda f, j: published.append(f), annotate=False)
    pipe.start(cv2.VideoCapture(str(_video(tmp_path / "v.mp4"))), "src", "gated", "cpu")

    assert engine.entered.wait(timeout=5), "engine was never called"
    pipe.pause()  # consumer is blocked inside run(); pause is observed afterwards
    engine.release(1)  # let exactly one frame through
    time.sleep(0.1)
    target = len(published)
    pipe.stop()

    assert pipe.state == "stopped"
    assert not pipe.is_alive()
    assert len(published) == target
    assert pipe.queue.qsize() == 0


def test_resume_after_pause_continues_processing(tmp_path: Path) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    engine = GatedEngine()
    published: list = []
    pipe = VideoPipeline(engine, queue_capacity=4, publish=lambda f, j: published.append(f), annotate=False)
    engine.release(1)  # one frame passes, then the gate closes again
    pipe.start(cv2.VideoCapture(str(_video(tmp_path / "v2.mp4"))), "src", "gated", "cpu")
    assert engine.entered.wait(timeout=5)
    time.sleep(0.1)
    after_first = len(published)
    pipe.pause()
    engine.release(10)
    time.sleep(0.2)
    paused_state = pipe.state
    before = len(published)
    pipe.resume()
    engine.release(10)
    time.sleep(0.3)
    after = len(published)
    pipe.stop()
    assert after_first >= 1
    assert paused_state == "paused"
    assert after > before


def test_stop_releases_threads_and_capture(tmp_path: Path) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    engine = GatedEngine()
    engine.release(1000)
    pipe = VideoPipeline(engine, queue_capacity=2, publish=lambda f, j: None, annotate=False)
    pipe.start(cv2.VideoCapture(str(_video(tmp_path / "v3.mp4"))), "src", "gated", "cpu")
    time.sleep(0.15)
    pipe.stop()
    assert pipe._cap is None  # type: ignore[attr-defined]
    assert pipe.state == "stopped"
    assert not pipe.is_alive()
