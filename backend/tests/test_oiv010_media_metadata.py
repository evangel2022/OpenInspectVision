"""OIV-010 regression tests: media metadata reliability (M3).

Covers the container-metadata hazards found in OIV-008/OIV-009:
  * VP8 WebM reporting a millisecond time base as FPS=1000 / frame_count=15125
  * a normal VP9 clip that must keep working
  * a normal mp4v clip (behaviour must not regress)
  * FPS = 0 / NaN / 1000, frame count = 0 / absurd
  * media with no usable timestamps
  * a clip that ends early or fails to decode

The real OIV-008 media is only used when present (it is git-ignored and never
ships); otherwise the fast synthetic cases still cover every rule.
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from openinspect.vision.media_metadata import (
    DURATION_TOLERANCE,
    MAX_PLAUSIBLE_FPS,
    MIN_PLAUSIBLE_FPS,
    derive_from_pts,
    plausible_fps,
    resolve_media_metadata,
)

REAL_MEDIA = Path(r"E:\AI-Robot\OpenInspectVision\artifacts\real-world-validation\media")
VP8_CLIP = REAL_MEDIA / "A_pedestrian_1080p25.webm"
VP9_CLIP = REAL_MEDIA / "B_cars_night_2160p.webm"


class FakeCapture:
    """Minimal stand-in for ``cv2.VideoCapture`` driven by a script."""

    def __init__(self, fps=0.0, frames=0.0, width=320, height=240) -> None:
        self._props = {
            cv2.CAP_PROP_FPS: fps,
            cv2.CAP_PROP_FRAME_COUNT: frames,
            cv2.CAP_PROP_FRAME_WIDTH: width,
            cv2.CAP_PROP_FRAME_HEIGHT: height,
            cv2.CAP_PROP_POS_MSEC: 0.0,
        }
        self._readable = True

    def get(self, prop):  # noqa: ANN001
        return self._props.get(prop, 0.0)

    def set(self, prop, value):  # noqa: ANN001
        return True

    def read(self):  # noqa: ANN201
        return (False, None) if not self._readable else (True, np.zeros((4, 4, 3), np.uint8))

    def isOpened(self) -> bool:  # noqa: N802
        return True

    def release(self) -> None:
        return None


def _write_clip(path: Path, frames: int = 30, fps: float = 25.0, size=(320, 240)) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert writer.isOpened()
    for i in range(frames):
        writer.write(np.full((size[1], size[0], 3), i * 5 % 255, np.uint8))
    writer.release()
    return path


# --------------------------------------------------------------------------- #
# pure helpers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (25.0, 25.0),
        (23.976, 23.976),
        (0.0, None),
        (-1.0, None),
        (math.nan, None),
        (math.inf, None),
        (None, None),
        (1000.0, None),
        (MIN_PLAUSIBLE_FPS / 2, None),
        (MAX_PLAUSIBLE_FPS + 1, None),
    ],
)
def test_plausible_fps_rejects_impossible_rates(value, expected):
    assert plausible_fps(value) == expected


def test_derive_from_pts_uses_median_interval():
    times = [i * 40.0 for i in range(10)]  # 25 fps
    fps, duration = derive_from_pts(times)
    assert fps == pytest.approx(25.0, abs=0.01)
    assert duration == pytest.approx(0.36, abs=0.001)


def test_derive_from_pts_ignores_a_single_stuck_timestamp():
    times = [0.0, 40.0, 80.0, 80.0, 120.0, 160.0]  # one duplicate
    fps, _ = derive_from_pts(times)
    assert fps == pytest.approx(25.0, abs=0.5)


@pytest.mark.parametrize("times", [[], [0.0], [0.0, 0.0], [5.0, 5.0, 5.0, 5.0]])
def test_derive_from_pts_returns_none_without_usable_timing(times):
    assert derive_from_pts(times) == (None, None)


# --------------------------------------------------------------------------- #
# container values that cannot be trusted
# --------------------------------------------------------------------------- #
def test_implausible_fps_and_frame_count_never_reach_duration(monkeypatch):
    """The OIV-008 VP8 case: FPS=1000 and frames=15125 must not become 605 s."""
    cap = FakeCapture(fps=1000.0, frames=15125)
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.sample_timing", lambda *a, **k: ([], [])
    )
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (None, None, None)
    )
    meta = resolve_media_metadata(cap)
    assert meta.fps is None
    assert meta.frame_count is None
    assert meta.duration_sec is None
    assert meta.metadata_confidence == "unavailable"
    assert any("implausible" in w for w in meta.warnings)
    # the bogus container value is preserved for diagnostics, never as the answer
    assert meta.container_frame_count == 15125


def test_zero_fps_is_not_substituted_with_a_guess(monkeypatch):
    cap = FakeCapture(fps=0.0, frames=100)
    monkeypatch.setattr("openinspect.vision.media_metadata.sample_timing", lambda *a, **k: ([], []))
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (None, None, None)
    )
    meta = resolve_media_metadata(cap)
    assert meta.fps is None
    assert meta.fps_source == "unavailable"


def test_nan_fps_is_rejected(monkeypatch):
    cap = FakeCapture(fps=math.nan, frames=100)
    monkeypatch.setattr("openinspect.vision.media_metadata.sample_timing", lambda *a, **k: ([], []))
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (None, None, None)
    )
    meta = resolve_media_metadata(cap)
    assert meta.fps is None


def test_zero_frame_count_does_not_divide_by_zero(monkeypatch):
    cap = FakeCapture(fps=25.0, frames=0)
    monkeypatch.setattr("openinspect.vision.media_metadata.sample_timing", lambda *a, **k: ([], []))
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (None, None, None)
    )
    meta = resolve_media_metadata(cap)
    assert meta.frame_count is None
    assert meta.duration_sec is None  # never frames/fps from an unknown count


def test_absurd_frame_count_is_discarded_when_decode_disagrees(monkeypatch):
    """A container claiming 1e6 frames loses to the decoded count."""
    cap = FakeCapture(fps=25.0, frames=1_000_000)
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.sample_timing",
        lambda *a, **k: ([0.0, 400.0, 800.0], [0.0, 40.0, 80.0, 120.0]),
    )
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (25.0, 25, 0.96)
    )
    meta = resolve_media_metadata(cap)
    assert meta.frame_count == 25
    assert meta.frame_count_source == "decoded"
    assert meta.fps == pytest.approx(25.0)


def test_no_timestamps_keeps_container_values_when_plausible(monkeypatch):
    cap = FakeCapture(fps=30.0, frames=300)
    monkeypatch.setattr("openinspect.vision.media_metadata.sample_timing", lambda *a, **k: ([], []))
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (None, None, None)
    )
    meta = resolve_media_metadata(cap)
    assert meta.fps == pytest.approx(30.0)
    assert meta.fps_source == "container"
    assert meta.frame_count == 300
    assert meta.frame_count_source == "container"
    assert meta.duration_sec == pytest.approx(10.0)


# --------------------------------------------------------------------------- #
# real files (skipped when the git-ignored validation media is absent)
# --------------------------------------------------------------------------- #
requires_vp8 = pytest.mark.skipif(not VP8_CLIP.is_file(), reason="OIV-008 VP8 clip not present")
requires_vp9 = pytest.mark.skipif(not VP9_CLIP.is_file(), reason="OIV-008 VP9 clip not present")


@requires_vp8
def test_real_vp8_clip_metadata_is_recovered():
    cap = cv2.VideoCapture(str(VP8_CLIP))
    try:
        assert cap.isOpened()
        # the container itself is broken - this is the premise of the test
        assert cap.get(cv2.CAP_PROP_FPS) > MAX_PLAUSIBLE_FPS
        meta = resolve_media_metadata(cap)
    finally:
        cap.release()

    assert meta.fps == pytest.approx(25.0, abs=0.5), "VP8 frame rate must come from timestamps"
    assert meta.frame_count == pytest.approx(375, abs=5)
    assert meta.duration_sec == pytest.approx(14.96, abs=0.5)
    assert meta.frame_count_source in ("decoded", "pts")
    assert meta.metadata_confidence == "verified"
    # never the bogus container numbers
    assert meta.frame_count != 15125
    assert meta.duration_sec is None or meta.duration_sec < 60


@requires_vp9
def test_real_vp9_clip_metadata_stays_correct():
    cap = cv2.VideoCapture(str(VP9_CLIP))
    try:
        meta = resolve_media_metadata(cap)
    finally:
        cap.release()
    assert meta.fps == pytest.approx(24.0, abs=1.0)
    assert meta.frame_count == pytest.approx(372, abs=5)
    assert meta.duration_sec == pytest.approx(15.46, abs=0.7)


def test_normal_mp4_behaviour_is_unchanged(tmp_path: Path):
    clip = _write_clip(tmp_path / "normal.mp4", frames=30, fps=25.0)
    cap = cv2.VideoCapture(str(clip))
    try:
        meta = resolve_media_metadata(cap)
    finally:
        cap.release()
    assert meta.fps == pytest.approx(25.0, abs=1.0)
    assert meta.frame_count == pytest.approx(30, abs=1)
    assert meta.duration_sec == pytest.approx(30 / 25.0, abs=0.15)


def test_clip_that_ends_early_still_yields_consistent_metadata(tmp_path: Path):
    """A short clip must not be reported as longer than the container claims."""
    clip = _write_clip(tmp_path / "short.mp4", frames=10, fps=20.0)
    cap = cv2.VideoCapture(str(clip))
    try:
        meta = resolve_media_metadata(cap)
    finally:
        cap.release()
    if meta.frame_count is not None:
        assert meta.frame_count <= 12
    if meta.duration_sec is not None:
        assert meta.duration_sec < 2.0


def test_undecodable_file_returns_unavailable_metadata(tmp_path: Path):
    broken = tmp_path / "broken.webm"
    broken.write_bytes(b"not a real video file" * 10)
    cap = cv2.VideoCapture(str(broken))
    try:
        meta = resolve_media_metadata(cap)
    finally:
        cap.release()
    assert meta.fps is None
    assert meta.frame_count is None
    assert meta.duration_sec is None
    assert meta.metadata_confidence == "unavailable"


def test_decoded_count_is_never_used_as_the_media_frame_count(monkeypatch):
    """The frame counts stay distinct: container / decoded / processed.

    When the container is trustworthy its count is the media length and we do not
    probe-decode at all (``decoded_frame_count`` stays ``None``). When it is not
    trustworthy, the *decoded* count becomes the answer - and even then it is
    reported through ``frame_count`` with an explicit source, never mixed in from
    the runtime ``framesProcessed`` counter.
    """
    # trustworthy container: no probe count is recorded
    cap = FakeCapture(fps=25.0, frames=250)
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.sample_timing",
        lambda *a, **k: ([0.0, 2000.0, 4000.0, 6000.0, 8000.0, 10000.0], [0.0, 40.0, 80.0]),
    )
    meta = resolve_media_metadata(cap)
    assert meta.frame_count == 250
    assert meta.frame_count_source == "container"
    assert meta.container_frame_count == 250
    assert meta.decoded_frame_count is None

    # untrustworthy container: the decoded count is used, with its own source
    bad = FakeCapture(fps=1000.0, frames=15125)
    monkeypatch.setattr(
        "openinspect.vision.media_metadata.decode_timing", lambda *a, **k: (25.0, 375, 14.96)
    )
    resolved = resolve_media_metadata(bad)
    assert resolved.frame_count == 375
    assert resolved.frame_count_source == "decoded"
    assert resolved.container_frame_count == 15125
    # the bogus container count is never passed off as the media length
    assert resolved.frame_count != resolved.container_frame_count


def test_duration_tolerance_is_expressed_as_a_ratio():
    assert 0 < DURATION_TOLERANCE <= 0.05
