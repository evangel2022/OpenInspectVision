"""Execution-provider management for ONNX Runtime.

The product is model-agnostic and backend-agnostic: this module reports what the
*installed* ONNX Runtime build actually supports on *this* machine and never
claims GPU support that is not present. Enabling CUDA never modifies the OS,
drivers or environment variables — it only selects a provider that already
exists in the installed runtime.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Optional

log = logging.getLogger(__name__)

BACKEND_ORDER: tuple[str, ...] = ("cuda", "tensorrt", "openvino", "cpu")

# ONNX Runtime intra-op thread budget.
# Measured on the reference machine (20 logical CPUs) under a realistic mixed
# 640x426 / 1280x720 workload:
#   4 threads -> 11.1 ms/inference (~90 fps)
#   6 threads -> 25.4 ms
#   8 threads -> 24.4 ms
#  10 threads -> 43.9 ms
# Thread contention dominates, so the default is deliberately small. Operators
# override it with OIV_INFERENCE_THREADS (see Settings.inference_threads).
DEFAULT_INTRA_THREADS = 4


def _intra_threads(override: int | None) -> int:
    if override:
        return max(1, int(override))
    env = os.environ.get("OIV_INFERENCE_THREADS")
    if env and env.isdigit():
        return max(1, int(env))
    return DEFAULT_INTRA_THREADS


_PROVIDER_BY_BACKEND = {
    "cpu": "CPUExecutionProvider",
    "cuda": "CUDAExecutionProvider",
    "tensorrt": "TensorrtExecutionProvider",
    "openvino": "OpenVINOExecutionProvider",
}

_LABEL_BY_BACKEND = {
    "cpu": "CPU (ONNX Runtime)",
    "cuda": "NVIDIA CUDA",
    "tensorrt": "NVIDIA TensorRT",
    "openvino": "Intel OpenVINO",
    "dml": "DirectML",
}


@dataclass(frozen=True)
class ProviderStatus:
    backend: str
    label: str
    provider: str
    available: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "label": self.label,
            "provider": self.provider,
            "available": self.available,
            "detail": self.detail,
        }


def _gpu_present() -> Optional[str]:
    """Best-effort GPU name via nvidia-smi (read-only; never modifies anything)."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    name = out.stdout.strip().splitlines()[0].strip() if out.stdout.strip() else ""
    return name or None


class ExecutionProviderManager:
    """Discovers available execution providers and picks one for a request."""

    def __init__(self) -> None:
        self._ort_version: Optional[str] = None
        self._providers: list[str] = []
        self._gpu_name: Optional[str] = None
        self._probed = False

    def _probe(self) -> None:
        if self._probed:
            return
        self._probed = True
        try:
            import onnxruntime as ort  # noqa: PLC0415 - heavy, lazy

            self._ort_version = ort.__version__
            self._providers = list(ort.get_available_providers())
        except Exception as exc:  # noqa: BLE001 - report, never crash the API
            log.warning("onnxruntime unavailable: %s", exc)
            self._providers = []
        self._gpu_name = _gpu_present()

    @property
    def ort_version(self) -> str:
        self._probe()
        return self._ort_version or "not installed"

    @property
    def providers(self) -> list[str]:
        self._probe()
        return list(self._providers)

    def status(self) -> list[ProviderStatus]:
        self._probe()
        out: list[ProviderStatus] = []
        for backend in ("cpu", "cuda", "tensorrt", "openvino"):
            provider = _PROVIDER_BY_BACKEND[backend]
            available = provider in self._providers
            if backend == "cpu":
                detail = f"onnxruntime {self.ort_version} · {_intra_threads(None)} intra-op threads"
            elif backend == "cuda":
                detail = (
                    "CUDAExecutionProvider available"
                    if available
                    else (
                        f"GPU detected ({self._gpu_name}) but the installed onnxruntime build has no CUDA provider"
                        if self._gpu_name
                        else "no NVIDIA GPU detected"
                    )
                )
            elif available:
                detail = f"{provider} available"
            else:
                detail = "not available in this onnxruntime build"
            out.append(
                ProviderStatus(
                    backend=backend,
                    label=_LABEL_BY_BACKEND[backend],
                    provider=provider,
                    available=available,
                    detail=detail,
                )
            )
        return out

    def resolve(self, requested: str | None) -> tuple[str, list[str], list[str]]:
        """Return (backend, providers, warnings) for a requested backend.

        Falls back to CPU (never silently to a different GPU backend) and
        returns human-readable warnings so the UI can explain the downgrade.
        """
        self._probe()
        warnings: list[str] = []
        want = (requested or "auto").lower()
        if want in ("auto", ""):
            want = next((b for b in BACKEND_ORDER if _PROVIDER_BY_BACKEND[b] in self._providers), "cpu")
        if want not in _PROVIDER_BY_BACKEND:
            warnings.append(f"unknown backend '{want}', using CPU")
            want = "cpu"
        provider = _PROVIDER_BY_BACKEND[want]
        if provider not in self._providers:
            if want != "cpu":
                warnings.append(
                    f"{_LABEL_BY_BACKEND.get(want, want)} is not available on this installation; "
                    "using CPUExecutionProvider"
                )
            want = "cpu"
            provider = "CPUExecutionProvider"
        providers = [p for p in (provider, "CPUExecutionProvider") if p in self._providers]
        providers = list(dict.fromkeys(providers))  # de-duplicate, keep order
        if self._gpu_name and "cuda" not in providers:
            warnings.append(
                f"NVIDIA GPU '{self._gpu_name}' present, but inference runs on CPU: CUDA execution provider "
                "is not installed (pip onnxruntime-gpu + matching CUDA runtime required; not changed by this product)"
            )
        return want, providers, warnings

    @staticmethod
    def session_options(providers: list[str], intra_threads: int | None = None):  # noqa: ANN205
        import onnxruntime as ort  # noqa: PLC0415

        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.intra_op_num_threads = _intra_threads(intra_threads)
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        return opts

    @staticmethod
    def default_threads() -> int:
        return _intra_threads(None)

    @staticmethod
    def platform_note() -> str:
        return f"{sys.platform} / python {sys.version.split()[0]}"
