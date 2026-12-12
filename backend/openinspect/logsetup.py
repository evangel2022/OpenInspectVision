"""Structured logging with rotation and disk protection (Phase 4, OIV-004 §三.5–6).

Format: one line per event, machine-parseable:

    2026-12-12T07:15:03+08:00 INFO  openinspect.app          msg="task started" task_id=INS-0003 run_id=run-…

Guarantees:
* every record carries ``timestamp``, ``level``, ``module``, ``message`` and —
  when bound by ``bind_context()`` or passed via ``extra=`` — ``task_id``,
  ``run_id``, ``error_code``;
* writes go to stderr (uvicorn-compatible) **and** to a rotating file under
  ``<data_dir>/logs/openinspect.log`` (5 MiB × 5 files ≈ 25 MiB ceiling);
* if the log directory is unwritable or the free disk is below the guard, file
  logging is disabled with a warning instead of failing the service.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import shutil
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Optional

LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "openinspect.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5
MIN_FREE_BYTES = 512 * 1024 * 1024  # do not write logs under 512 MiB free

#: Per-request / per-task context propagated to log records.
_context: ContextVar[dict[str, Any]] = ContextVar("openinspect_log_context", default={})

#: Attribute names the standard formatter already consumes.
_RESERVED = set(
    "name msg args levelname levelno pathname filename module exc_info exc_text stack_info lineno funcName "
    "created msecs relativeCreated thread threadName processName process message asctime".split()
)


def bind_context(**fields: Any) -> None:
    """Attach task/run identifiers to every log record emitted in this context."""
    current = dict(_context.get())
    current.update({k: v for k, v in fields.items() if v is not None})
    _context.set(current)


def clear_context() -> None:
    _context.set({})


def current_context() -> dict[str, Any]:
    return dict(_context.get())


class ContextFormatter(logging.Formatter):
    """``ts LEVEL module msg key=value …`` — stable and easy to grep."""

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, Any] = dict(_context.get())
        for key, value in record.__dict__.items():
            if key in _RESERVED or key.startswith("_") or key == "module_name":
                continue
            fields[key] = value
        # Never let a field shadow a built-in LogRecord attribute.
        for shadow in ("module", "message", "asctime", "name", "msg", "args"):
            fields.pop(shadow, None)
        module = record.name
        base = f"{self.formatTime(record, '%Y-%m-%dT%H:%M:%S%z')} {record.levelname:<5} {module:<26} {record.getMessage()}"
        if fields:
            pairs = []
            for key in sorted(fields):
                value = fields[key]
                if value is None:
                    continue
                text = str(value).replace(" ", "_").replace("\n", "\\n")
                pairs.append(f"{key}={text}")
            if pairs:
                base += "  " + " ".join(pairs)
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


class _ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        if not hasattr(record, "module_name"):
            record.module_name = record.name  # type: ignore[attr-defined]
        return True


def _free_bytes(path: Path) -> Optional[int]:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def setup_logging(
    *,
    data_dir: Path,
    level: str = "INFO",
    to_file: bool = True,
    quiet_uvicorn: bool = True,
) -> dict[str, Any]:
    """Configure root logging; returns a status dict for the health report."""
    status: dict[str, Any] = {"level": level.upper(), "file": None, "fileEnabled": False, "warnings": []}
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(root.handlers):
        if getattr(handler, "_oiv", False):
            root.removeHandler(handler)

    formatter = ContextFormatter()
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    console.addFilter(_ContextFilter())
    console._oiv = True  # type: ignore[attr-defined]
    root.addHandler(console)

    if to_file:
        log_dir = Path(data_dir) / LOG_DIR_NAME
        free = None
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            free = _free_bytes(log_dir)
            if free is not None and free < MIN_FREE_BYTES:
                raise OSError(f"only {free // (1024 * 1024)} MiB free")
            handler = logging.handlers.RotatingFileHandler(
                log_dir / LOG_FILE_NAME, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
            )
            handler.setFormatter(formatter)
            handler.addFilter(_ContextFilter())
            handler._oiv = True  # type: ignore[attr-defined]
            root.addHandler(handler)
            status["file"] = str(log_dir / LOG_FILE_NAME)
            status["fileEnabled"] = True
            status["maxBytes"] = MAX_BYTES
            status["backupCount"] = BACKUP_COUNT
        except OSError as exc:
            status["warnings"].append(f"file logging disabled: {exc}")

    if quiet_uvicorn:
        # Route uvicorn's own loggers through the same formatter.
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            lg = logging.getLogger(name)
            lg.handlers = []
            lg.propagate = True
    logging.getLogger("openinspect").info("logging configured", **{})
    return status


def log_rotation_status(data_dir: Path) -> dict[str, Any]:
    """Information for the health endpoint (sizes, free disk)."""
    log_dir = Path(data_dir) / LOG_DIR_NAME
    files = []
    total = 0
    if log_dir.is_dir():
        for entry in sorted(log_dir.glob(f"{LOG_FILE_NAME}*")):
            try:
                size = entry.stat().st_size
            except OSError:
                continue
            files.append({"name": entry.name, "sizeBytes": size})
            total += size
    free = _free_bytes(log_dir if log_dir.exists() else Path(data_dir))
    return {
        "directory": str(log_dir),
        "files": files,
        "totalBytes": total,
        "maxTotalBytes": MAX_BYTES * (BACKUP_COUNT + 1),
        "freeBytes": free,
        "diskGuardBytes": MIN_FREE_BYTES,
        "ok": free is None or free >= MIN_FREE_BYTES,
    }
