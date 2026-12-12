"""Hardware / runtime capability probing (read-only).

Only facts that can actually be read on this machine are reported. GPU facts
come from NVML through ``nvidia-smi`` when available; if it is absent the GPU
is reported as ``None`` rather than guessed.
"""

from __future__ import annotations

import json
import platform
import shutil
import socket
import subprocess
from dataclasses import dataclass
from typing import Any, Optional

import psutil


@dataclass(frozen=True)
class GpuInfo:
    name: str
    driver: str
    vram_total_mb: int


def probe_gpu() -> Optional[GpuInfo]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [
                exe,
                "--query-gpu=name,driver_version,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = out.stdout.strip().splitlines()[0] if out.stdout.strip() else ""
    if not line:
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 3:
        return None
    try:
        vram = int(float(parts[2]))
    except ValueError:
        vram = 0
    return GpuInfo(name=parts[0], driver=parts[1], vram_total_mb=vram)


def probe_backends() -> list[dict[str, Any]]:
    """Execution-provider availability as reported by the installed ONNX Runtime."""
    try:
        import onnxruntime as ort  # imported lazily: slow to import
    except Exception:  # noqa: BLE001 - optional dependency
        return [
            {"backend": "cpu", "label": "CPU (ONNX Runtime)", "available": False, "detail": "onnxruntime not installed"},
        ]
    providers = set(ort.get_available_providers())
    gpu = probe_gpu()
    has_cuda_ep = "CUDAExecutionProvider" in providers
    return [
        {"backend": "cpu", "label": "CPU (ONNX Runtime)", "available": "CPUExecutionProvider" in providers,
         "detail": f"onnxruntime {ort.__version__}"},
        {"backend": "cuda", "label": "NVIDIA CUDA", "available": has_cuda_ep,
         "detail": (f"CUDAExecutionProvider present" if has_cuda_ep else
                    ("GPU detected, CUDA execution provider not installed" if gpu else "no CUDA provider"))},
        {"backend": "tensorrt", "label": "NVIDIA TensorRT", "available": "TensorrtExecutionProvider" in providers,
         "detail": "TensorrtExecutionProvider" if "TensorrtExecutionProvider" in providers else "not available"},
        {"backend": "openvino", "label": "Intel OpenVINO", "available": "OpenVINOExecutionProvider" in providers,
         "detail": "OpenVINOExecutionProvider" if "OpenVINOExecutionProvider" in providers else "not available (out of 0.1.0 scope)"},
    ]


def probe_device() -> dict[str, Any]:
    cpu = platform.processor() or platform.machine() or "unknown"
    physical = psutil.cpu_count(logical=False) or 0
    logical = psutil.cpu_count(logical=True) or 0
    mem = psutil.virtual_memory()
    gpu = probe_gpu()
    return {
        "id": socket.gethostname().lower(),
        "hostname": socket.gethostname(),
        "platform": platform.system(),
        "arch": platform.machine(),
        "cpuModel": cpu,
        "cpuCores": physical,
        "cpuThreads": logical,
        "ramTotalMb": int(mem.total / (1024 * 1024)),
        "gpu": {"name": gpu.name, "driver": gpu.driver, "vramTotalMb": gpu.vram_total_mb} if gpu else None,
    }


def probe_resources() -> dict[str, Any]:
    """Live CPU / memory sample (real measurement)."""
    mem = psutil.virtual_memory()
    return {
        "cpuPct": round(psutil.cpu_percent(interval=None), 1),
        "memPct": round(mem.percent, 1),
        "memUsedMb": int(mem.used / (1024 * 1024)),
    }


def runtime_fingerprint() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
    }
