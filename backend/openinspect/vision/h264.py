"""H.264 encoding for the live frame stream (optional, opt-in).

The WebSocket transport is the bottleneck on full frames (~130 KB as JPEG per
frame over the loopback socket). ``av`` (PyAV) bundles an FFmpeg build that
includes **GPL** components (libx264/libx265), so this module is deliberately
**lazy** (Phase 4 licence hardening, OIV-004 §四):

* importing this module never imports ``av`` and never initialises libx264;
* ``probe_h264()`` is only called when the operator explicitly opts in with
  ``OIV_STREAM_CODEC=h264``;
* the default configuration (``jpeg``) therefore executes **no GPL code at all**,
  which keeps the runtime redistributable under the LGPL/BSD/MIT/Apache stack of
  OpenCV + ONNX Runtime + NumPy.

See ``THIRD_PARTY_LICENSES.md`` §"Native media components" for the evidence.

Each frame is encoded as an independent IDR access unit (``g=1``): the pipeline
drops frames rather than queueing them, so a sequence of intra frames is the
simplest thing a browser can decode.
"""

from __future__ import annotations

import base64
import logging
from fractions import Fraction
from typing import Any, Optional

import time

import cv2
import numpy as np

log = logging.getLogger(__name__)

H264_MIME = "video/mp4; codecs=avc1"
JPEG_MIME = "image/jpeg"

#: Runtime permission to use the GPL-licensed encoder. Off unless the operator
#: sets ``OIV_STREAM_CODEC=h264`` AND ``OIV_ALLOW_GPL_CODECS=1``.
GPL_ACK_ENV = "OIV_ALLOW_GPL_CODECS"

_probed: bool | None = None


def gpl_acknowledged() -> bool:
    import os  # noqa: PLC0415

    return os.environ.get(GPL_ACK_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def _probe_h264() -> bool:
    """Instantiate a libx264 encoder once. GPL code path — only on explicit opt-in."""
    try:
        import av  # noqa: PLC0415

        codec = av.CodecContext.create("libx264", "w")
        codec.width, codec.height = 64, 64
        codec.pix_fmt = "yuv420p"
        codec.time_base = Fraction(1, 30)
        codec.open()
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("libx264 unavailable (%s); stream uses JPEG", exc)
        return False


def probe_h264(force: bool = False) -> bool:
    """Availability gate for the H.264 stream encoder (cached, lazy).

    Returns ``False`` — without importing PyAV — unless the operator has both
    selected the h264 codec and acknowledged the GPL obligation.
    """
    global _probed
    if _probed is not None and not force:
        return _probed
    if not gpl_acknowledged():
        log.info(
            "H.264 stream disabled: %s is not set (GPL-licensed libx264 stays unloaded); using JPEG",
            GPL_ACK_ENV,
        )
        _probed = False
        return False
    _probed = _probe_h264()
    if _probed:
        log.warning("H.264 streaming enabled with GPL-licensed libx264 (acknowledged via %s)", GPL_ACK_ENV)
    return _probed


def h264_available() -> bool:
    """Backwards-compatible name used by the runtime; never activates GPL code."""
    return probe_h264()


def encode_jpeg_b64(frame: np.ndarray, quality: int = 50) -> Optional[str]:
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return None
    return base64.b64encode(buf.tobytes()).decode("ascii")


def encode_h264_b64(frame: np.ndarray, crf: int = 28) -> Optional[str]:
    """Encode one access unit (Annex-B, base64) with a persistent intra-only encoder.

    One encoder instance is reused across frames (creating a libx264 context per
    frame costs ~10 ms). ``g=1`` keeps every frame a keyframe so a dropped frame
    never corrupts the next one.
    """
    if not probe_h264():
        return None
    import av  # noqa: PLC0415

    global _ENCODER_STATE
    height, width = frame.shape[:2]
    state = _ENCODER_STATE
    if state is None or state[0] != (width, height):
        codec = av.CodecContext.create("libx264", "w")
        codec.width = width
        codec.height = height
        codec.pix_fmt = "yuv420p"
        codec.time_base = Fraction(1, 30)
        codec.bit_rate = 2_500_000
        codec.options = {"preset": "ultrafast", "tune": "zerolatency", "crf": str(crf), "g": "1"}
        codec.open()
        state = ((width, height), codec)
        _ENCODER_STATE = state
    codec = state[1]
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    try:
        packets = codec.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24"))
    except Exception as exc:  # noqa: BLE001
        log.debug("h264 encode failed: %s", exc)
        _ENCODER_STATE = None
        return None
    if not packets:
        return None
    return base64.b64encode(b"".join(bytes(p) for p in packets)).decode("ascii")


_ENCODER_STATE: Optional[tuple[tuple[int, int], Any]] = None


class FrameEncoder:
    """Per-frame encoder facade used by the pipeline (single-threaded use)."""

    def __init__(self, prefer_h264: bool = True) -> None:
        # probe_h264() never imports PyAV unless the operator opted into GPL codecs.
        self.mime = H264_MIME if (prefer_h264 and probe_h264()) else JPEG_MIME
        self._ema_ms = 0.0
        self.last_bytes = 0

    def encode(self, frame: np.ndarray) -> Optional[str]:
        start = time.perf_counter()
        data: Optional[str] = None
        if self.mime == H264_MIME:
            data = encode_h264_b64(frame)
            if data is None:
                self.mime = JPEG_MIME  # degrade once, never fail the frame
        if data is None:
            data = encode_jpeg_b64(frame)
        elapsed = (time.perf_counter() - start) * 1000.0
        self._ema_ms = elapsed if self._ema_ms == 0 else self._ema_ms * 0.8 + elapsed * 0.2
        self.last_bytes = len(data) if data else 0
        return data

    def info(self) -> dict[str, Any]:
        return {"mime": self.mime, "avgEncodeMs": round(self._ema_ms, 2), "lastBytes": self.last_bytes}
