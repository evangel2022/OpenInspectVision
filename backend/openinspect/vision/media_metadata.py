"""Reliable media metadata extraction (OIV-010 M3).

Container metadata from OpenCV/FFmpeg is not always trustworthy. The clearest
example found in OIV-008/OIV-009 is a WebM/VP8 clip whose muxer time base is in
milliseconds, which FFmpeg surfaces as::

    CAP_PROP_FPS         = 1000.0     (the time-base denominator)
    CAP_PROP_FRAME_COUNT = 15125      (the duration in milliseconds)

while the real clip is 25 fps / 375 frames / ~14.96 s.

This module never invents values:

* every field records **where it came from** (``fps_source`` etc.);
* a value that cannot be established is left ``None`` and the confidence
  degrades to ``unavailable``;
* presentation timestamps are the preferred time base whenever they are usable;
* the container's frame count is kept separately from the decoded frame count so
  one can never be passed off as the other.

The functions are pure (they only read from an already opened
``cv2.VideoCapture``) so they are cheap to unit-test with synthetic inputs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import cv2

#: A frame rate outside this range is not physically plausible for the sources
#: this product accepts; the container value is then discarded.
MIN_PLAUSIBLE_FPS = 0.5
MAX_PLAUSIBLE_FPS = 240.0

#: Two durations are considered to agree when they differ by less than this.
DURATION_TOLERANCE = 0.02  # 2 %

#: How many *evenly spaced* probe points to visit when deriving the clip
#: duration. We seek to each probe point and read one frame, so the cost is
#: O(probes), not O(frames).
PTS_PROBES = 24

#: How many consecutive frames to read at the start to measure the real frame
#: period. Frame rate must come from *adjacent* frames, never from the spacing
#: of the sparse probe points.
ADJACENT_SAMPLES = 12

#: When the container's frame count cannot be trusted, the only way to learn the
#: true clip length may be a full decode. Guard it so an absurdly long clip does
#: not stall the import: stop after this many frames even then.
MAX_FULL_DECODE_FRAMES = 20_000


@dataclass
class MediaMetadata:
    """Cross-validated media metadata with explicit provenance."""

    fps: Optional[float] = None
    duration_sec: Optional[float] = None
    frame_count: Optional[int] = None
    container_frame_count: Optional[int] = None
    decoded_frame_count: Optional[int] = None
    fps_source: str = "unavailable"
    frame_count_source: str = "unavailable"
    duration_source: str = "unavailable"
    metadata_confidence: str = "unavailable"
    warnings: list[str] = field(default_factory=list)

    def as_kwargs(self) -> dict:
        return {
            "fps": self.fps if self.fps is not None else 0.0,
            "duration_sec": self.duration_sec,
            "frame_count": self.frame_count,
            "container_frame_count": self.container_frame_count,
            "decoded_frame_count": self.decoded_frame_count,
            "fps_source": self.fps_source,
            "frame_count_source": self.frame_count_source,
            "duration_source": self.duration_source,
            "metadata_confidence": self.metadata_confidence,
            "metadata_warnings": list(self.warnings),
        }


def _finite(value: Optional[float]) -> bool:
    """True when ``value`` is a real, finite number (rejects NaN and inf)."""
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def plausible_fps(value: Optional[float]) -> Optional[float]:
    """Return ``value`` when it is a plausible frame rate, else ``None``."""
    if not _finite(value):
        return None
    fps = float(value)
    if fps < MIN_PLAUSIBLE_FPS or fps > MAX_PLAUSIBLE_FPS:
        return None
    return round(fps, 3)


def sample_timing(cap: cv2.VideoCapture, probes: int = PTS_PROBES) -> tuple[list[float], list[float]]:
    """Probe presentation timestamps across the whole clip.

    Returns ``(spread_times, adjacent_times)``:

    * ``spread_times`` - timestamps of evenly spaced probe points across the whole
      clip; their *span* gives the true duration. Their intervals are NOT frame
      intervals (they are separated by many frames), so they must never be used
      to derive a frame rate.
    * ``adjacent_times`` - timestamps of a short run of *consecutive* frames at the
      start; their median interval is the real frame period.

    The capture position is restored to the start afterwards.
    """
    spread: list[float] = []
    adjacent: list[float] = []
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        # --- consecutive run for the frame rate -------------------------------
        limit = ADJACENT_SAMPLES
        while len(adjacent) < limit:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            value = cap.get(cv2.CAP_PROP_POS_MSEC)
            if _finite(value):
                adjacent.append(float(value))

        hint = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        total = int(hint) if _finite(hint) and int(hint) > 1 else 0
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        first_ok, frame = cap.read()
        if not first_ok or frame is None:
            return [], adjacent
        spread.append(float(cap.get(cv2.CAP_PROP_POS_MSEC) or 0.0))
        if total > 1:
            step = max(1, total // probes)
            for index in range(step, total, step):
                cap.set(cv2.CAP_PROP_POS_FRAMES, index)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                value = cap.get(cv2.CAP_PROP_POS_MSEC)
                if _finite(value):
                    spread.append(float(value))
                if len(spread) >= probes:
                    break
        else:
            for fraction in (i / probes for i in range(1, probes)):
                cap.set(cv2.CAP_PROP_POS_AVI_RATIO, fraction)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                value = cap.get(cv2.CAP_PROP_POS_MSEC)
                if _finite(value):
                    spread.append(float(value))
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    except Exception:  # noqa: BLE001 - a decoder that cannot seek still has no PTS
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        except Exception:  # noqa: BLE001
            pass
        return [], adjacent
    return spread, adjacent


def decode_timing(
    cap: cv2.VideoCapture, limit: int = MAX_FULL_DECODE_FRAMES
) -> tuple[Optional[float], Optional[int], Optional[float]]:
    """Decode from the start and return ``(fps, frames, duration_sec)``.

    Last-resort path, used only when the container's frame count is absent or
    implausible **and** seeking does not reach the end of the clip (some WebM/VP8
    files cannot be indexed for seeking at all, yet decode perfectly from start
    to finish). It is exact - every frame is decoded and its timestamp read - but
    costs one full pass at import time.
    """
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    except Exception:  # noqa: BLE001
        return None, None, None
    times: list[float] = []
    try:
        while len(times) < limit:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            value = cap.get(cv2.CAP_PROP_POS_MSEC)
            if _finite(value):
                times.append(float(value))
    except Exception:  # noqa: BLE001
        return None, None, None
    finally:
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        except Exception:  # noqa: BLE001
            pass
    if len(times) < 3:
        return None, None, None
    fps, duration = derive_from_pts(times)
    return fps, len(times), duration


def derive_from_pts(times: list[float]) -> tuple[Optional[float], Optional[float]]:
    """Derive ``(fps, duration_sec)`` from presentation timestamps.

    Only a *median frame interval* is used for the frame rate: it is robust
    against a single stuck or out-of-order timestamp. Duration comes from the
    observed span. Returns ``(None, None)`` when the timestamps carry no usable
    timing information (all zero, monotonic but degenerate, etc.).
    """
    if len(times) < 3:
        return None, None
    deltas = [b - a for a, b in zip(times[:-1], times[1:])]
    positive = sorted(d for d in deltas if _finite(d) and d > 0)
    if not positive:
        return None, None
    median_delta_ms = positive[len(positive) // 2]
    if not _finite(median_delta_ms) or median_delta_ms <= 0:
        return None, None
    fps = plausible_fps(1000.0 / median_delta_ms)
    span_ms = times[-1] - times[0]
    duration = round(span_ms / 1000.0, 3) if _finite(span_ms) and span_ms > 0 else None
    return fps, duration


def resolve_media_metadata(cap: cv2.VideoCapture, sample_pts_for_timing: bool = True) -> MediaMetadata:
    """Cross-validate container metadata against presentation timestamps.

    Rules (see OIV-009 §6.4):

    1. FPS: use the container value only when plausible; otherwise derive it
       from PTS; otherwise leave it unavailable.
    2. Frame count: use the container value only when it agrees with
       ``duration x fps`` (or with the PTS-derived duration). A container count
       that is wildly inconsistent is discarded rather than used.
    3. Duration: prefer the PTS span; fall back to ``frames / fps`` **only** when
       the frame count was accepted; otherwise unavailable.
    4. Nothing is ever filled in with a guessed constant.
    """
    meta = MediaMetadata()

    container_fps = cap.get(cv2.CAP_PROP_FPS)
    container_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    meta.container_frame_count = (
        int(container_frames) if _finite(container_frames) and int(container_frames) > 0 else None
    )

    fps_ok = plausible_fps(container_fps)
    fps_implausible = fps_ok is None and _finite(container_fps) and float(container_fps) > 0
    if fps_implausible:
        meta.warnings.append(f"container FPS {float(container_fps):g} implausible; ignored")

    pts_fps: Optional[float] = None
    pts_duration: Optional[float] = None
    probe_frames: Optional[int] = None
    if sample_pts_for_timing:
        spread, adjacent = sample_timing(cap)
        # frame rate from *adjacent* frames; duration from the *span* of the
        # evenly spread probes across the whole clip.
        fps_from_adjacent, _ = derive_from_pts(adjacent)
        _, span_duration = derive_from_pts(spread)
        probe_frames = len(spread) if spread else None
        pts_fps, pts_duration = fps_from_adjacent, span_duration

    # The container frame count is only worth trusting when its own FPS was
    # plausible: a muxer that reports 1000 fps usually reports a bogus count too
    # (e.g. the duration in milliseconds).
    container_frames_trustworthy = (
        meta.container_frame_count is not None and fps_ok is not None and not fps_implausible
    )

    # Only verify consistency against the probe span when the probes actually
    # covered the clip. A probe span that is much shorter than the claimed
    # duration means the decoder could not seek (some WebM/VP8 files), not that
    # the frame count is wrong - so that case must not downgrade the container.
    probes_covered_clip = True
    if container_frames_trustworthy and pts_duration is not None and pts_fps:
        expected = pts_duration * pts_fps
        probes_covered_clip = (
            abs(meta.container_frame_count - expected) / max(expected, 1.0) <= DURATION_TOLERANCE
        )

    if container_frames_trustworthy and not probes_covered_clip:
        # Either the count really is wrong, or the probes could not reach the end.
        # A full decode settles it exactly.
        full_fps, full_frames, full_duration = decode_timing(cap)
        if full_duration is not None:
            meta.decoded_frame_count = full_frames
            if meta.container_frame_count is not None and full_frames is not None:
                drift = abs(meta.container_frame_count - full_frames) / max(full_frames, 1)
                if drift <= DURATION_TOLERANCE:
                    # the container was right after all; keep its count
                    pts_duration = full_duration
                    pts_fps = full_fps if full_fps is not None else pts_fps
                else:
                    container_frames_trustworthy = False
                    meta.warnings.append(
                        f"container frame count {meta.container_frame_count} disagrees with "
                        f"{full_frames} decoded frames; using the decoded count"
                    )
                    pts_fps = full_fps if full_fps is not None else pts_fps
                    pts_duration = full_duration
    elif not container_frames_trustworthy and sample_pts_for_timing:
        full_fps, full_frames, full_duration = decode_timing(cap)
        if full_duration is not None:
            meta.warnings.append("container frame count unusable; measured by full decode")
            pts_fps = full_fps if full_fps is not None else pts_fps
            pts_duration = full_duration
            meta.decoded_frame_count = full_frames
        elif probe_frames is not None:
            meta.decoded_frame_count = probe_frames

    if pts_fps is not None:
        meta.fps, meta.fps_source = pts_fps, "pts"
        if fps_ok is not None and abs(fps_ok - pts_fps) > max(1.0, 0.02 * pts_fps):
            meta.warnings.append(f"container FPS {fps_ok:g} disagrees with PTS FPS {pts_fps:g}; using PTS")
    elif fps_ok is not None:
        meta.fps, meta.fps_source = fps_ok, "container"
    else:
        meta.fps, meta.fps_source = None, "unavailable"
        meta.warnings.append("frame rate unavailable from container and timestamps")

    # --- frame count: accept the container value only if it is consistent -----
    accepted_frames: Optional[int] = None
    if meta.decoded_frame_count is not None and not container_frames_trustworthy:
        # authoritative count from the full decode
        accepted_frames = meta.decoded_frame_count
        meta.frame_count_source = "decoded"
    elif meta.container_frame_count is not None and container_frames_trustworthy:
        accepted_frames = meta.container_frame_count
        meta.frame_count_source = "container"

    if accepted_frames is None and pts_duration is not None and meta.fps:
        accepted_frames = max(1, int(round(pts_duration * meta.fps)))
        meta.frame_count_source = "pts"
    meta.frame_count = accepted_frames

    # --- duration: prefer timestamps, then a *verified* frame count -----------
    if pts_duration is not None:
        meta.duration_sec, meta.duration_source = pts_duration, "pts"
    elif meta.frame_count and meta.fps:
        meta.duration_sec = round(meta.frame_count / meta.fps, 3)
        meta.duration_source = "container"
    else:
        meta.duration_sec, meta.duration_source = None, "unavailable"

    # --- confidence summary --------------------------------------------------
    if meta.fps is None or meta.frame_count is None:
        meta.metadata_confidence = "unavailable"
    elif meta.frame_count_source in ("decoded", "pts") and meta.fps_source == "pts":
        meta.metadata_confidence = "verified"
    elif meta.frame_count_source == "container" and meta.fps_source == "container":
        meta.metadata_confidence = "verified"
    else:
        meta.metadata_confidence = "estimated"

    return meta
