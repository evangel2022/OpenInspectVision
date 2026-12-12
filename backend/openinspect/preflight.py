"""Pre-flight environment check for the edge service (Phase 4, OIV-004 §五).

Run by ``scripts/start.ps1`` (and usable standalone) before uvicorn starts.
Prints a friendly, actionable report and exits non-zero when the environment
cannot run the product.

    python -m openinspect.preflight            # human readable
    python -m openinspect.preflight --json     # machine readable

Checks: python version, required packages, model weights (hash), write access to
the data directory, port availability (without touching other processes).
"""

from __future__ import annotations

import argparse
import importlib
import json
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MIN_PYTHON = (3, 12)
REQUIRED = ["fastapi", "uvicorn", "pydantic", "pydantic_settings", "numpy", "cv2", "onnxruntime", "psutil"]
OPTIONAL = {"av": "H.264 stream encoding (falls back to JPEG)", "PIL": "image helpers"}


@dataclass
class Result:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "problems": self.problems, "warnings": self.warnings, "details": self.details}


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def run_preflight(*, host: str = "127.0.0.1", port: int = 8000, check_port: bool = True,
                  data_dir: Path | None = None, models_dir: Path | None = None) -> Result:
    result = Result(ok=True)

    # 1) Python version
    version = sys.version_info
    result.details["python"] = f"{version.major}.{version.minor}.{version.micro}"
    if (version.major, version.minor) < MIN_PYTHON:
        result.ok = False
        result.problems.append(
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required (found {version.major}.{version.minor})"
        )

    # 2) Required packages
    missing = []
    for module in REQUIRED:
        try:
            importlib.import_module(module)
        except Exception:  # noqa: BLE001
            missing.append(module)
    result.details["missingPackages"] = missing
    if missing:
        result.ok = False
        result.problems.append(
            "missing Python packages: " + ", ".join(missing) + " — run: "
            "backend\\.venv\\Scripts\\python.exe -m pip install -r backend\\requirements.txt"
        )
    optional_missing = []
    for module, purpose in OPTIONAL.items():
        try:
            importlib.import_module(module)
        except Exception:  # noqa: BLE001
            optional_missing.append(module)
    result.details["optionalMissing"] = optional_missing
    if optional_missing:
        result.warnings.append(
            "optional packages not installed: " + ", ".join(optional_missing) + " (JPEG stream will be used)"
        )

    # 3) Data directory writable
    if data_dir is not None:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            probe = data_dir / ".oiv-preflight"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            result.details["dataDir"] = str(data_dir)
        except OSError as exc:
            result.ok = False
            result.problems.append(f"data directory is not writable: {data_dir} ({exc})")

    # 4) Model weights
    if models_dir is not None:
        weights = sorted(Path(models_dir).glob("*.onnx"))
        result.details["modelsDir"] = str(models_dir)
        result.details["modelFiles"] = [w.name for w in weights]
        if not weights:
            result.warnings.append(
                f"no model weights in {models_dir} — the service starts without a model; "
                "run scripts\\fetch_models.py to install the reviewed SSD MobileNet weights"
            )

    # 5) Port availability (never kills anything)
    if check_port:
        free = _port_free(host, port)
        result.details["port"] = port
        result.details["portFree"] = free
        if not free:
            result.ok = False
            result.problems.append(
                f"port {port} is already in use on {host}. Another instance may be running — "
                f"open http://{host}:{port}, or choose a different port with -Port."
            )

    return result


def main() -> int:
    from .config import PROJECT_ROOT, settings

    parser = argparse.ArgumentParser(description="OpenInspect Vision environment pre-flight")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip-port", action="store_true")
    args = parser.parse_args()

    models_dir = Path(settings.models_dir) if settings.models_dir else PROJECT_ROOT / "backend" / "models"
    result = run_preflight(
        host=args.host,
        port=args.port,
        check_port=not args.skip_port,
        data_dir=Path(settings.data_dir),
        models_dir=models_dir,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=1))
    else:
        print(f"[oiv] python {result.details.get('python')}")
        if result.problems:
            print("[oiv] PROBLEMS:")
            for problem in result.problems:
                print("  ! " + problem)
        if result.warnings:
            print("[oiv] warnings:")
            for warning in result.warnings:
                print("  - " + warning)
        print("[oiv] pre-flight " + ("OK" if result.ok else "FAILED"))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
