"""Phase 4: GPL-licensed codecs must never load unless explicitly acknowledged.

OIV-004 §四 requires that the shipped default configuration not execute
GPL-licensed components. PyAV bundles an FFmpeg build with libx264 (GPL-2.0+),
so the H.264 stream encoder is gated behind ``OIV_ALLOW_GPL_CODECS=1``.
"""

from __future__ import annotations

import os
import sys

import pytest


@pytest.fixture(autouse=True)
def clean_gpl_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("OIV_ALLOW_GPL_CODECS", raising=False)
    # Reset the module-level probe cache between tests.
    import openinspect.vision.h264 as h264

    h264._probed = None  # noqa: SLF001 - cache reset under test
    yield
    h264._probed = None  # noqa: SLF001


def test_importing_h264_does_not_import_pyav() -> None:
    """Importing the module must not pull in the GPL-bundled PyAV build."""
    sys.modules.pop("av", None)
    import openinspect.vision.h264  # noqa: F401

    assert "av" not in sys.modules


def test_probe_is_disabled_by_default() -> None:
    sys.modules.pop("av", None)
    import openinspect.vision.h264 as h264

    assert h264.gpl_acknowledged() is False
    assert h264.probe_h264() is False
    assert "av" not in sys.modules, "PyAV (GPL components) must stay unloaded by default"


def test_frame_encoder_defaults_to_jpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    import openinspect.vision.h264 as h264

    encoder = h264.FrameEncoder(prefer_h264=True)
    assert encoder.mime == h264.JPEG_MIME
    assert "av" not in sys.modules


def test_opt_in_acknowledges_the_gpl_obligation(monkeypatch: pytest.MonkeyPatch) -> None:
    import openinspect.vision.h264 as h264

    monkeypatch.setenv("OIV_ALLOW_GPL_CODECS", "1")
    assert h264.gpl_acknowledged() is True
    # The probe may succeed or fail depending on the wheel; either way it is only
    # attempted after acknowledgement.
    available = h264.probe_h264(force=True)
    assert isinstance(available, bool)


def test_runtime_does_not_prefer_h264_without_ack(monkeypatch: pytest.MonkeyPatch) -> None:
    from openinspect.vision_runtime import VisionRuntime

    monkeypatch.setenv("OIV_STREAM_CODEC", "h264")
    monkeypatch.delenv("OIV_ALLOW_GPL_CODECS", raising=False)
    runtime = VisionRuntime(models_dir=__import__("pathlib").Path("."), data_dir=__import__("pathlib").Path("."))
    assert runtime.stream_prefer_h264 is False
