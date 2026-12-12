"""Pydantic schemas shared by the HTTP routers."""

from .vision import (  # noqa: F401
    BenchmarkRequest,
    DetectionOut,
    DetectorOut,
    FrameOut,
    LoadModelRequest,
    ModelOut,
    SessionState,
    SourceOut,
    StartRequest,
    SwitchModelRequest,
)
