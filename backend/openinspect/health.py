"""Startup health checks (Phase 4, OIV-004 §三.1).

Run once at startup before the service accepts traffic, and exposed through
``/api/v1/system/diagnostics`` so the UI can show an operational picture.

Checks:
* data directory writable                    (required)
* SQLite open + migrations + ``quick_check`` (required)
* input directory (uploads) writable         (required)
* model directory present + models verified  (degraded if unusable)
* vision engine state                        (degraded if no model loaded)
* log directory writable                     (warn only)
* free disk space                           (warn when low)
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

OK = "ok"
WARN = "warn"
FAIL = "fail"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    code: Optional[str] = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "detail": self.detail, "code": self.code, "data": self.data}


def _writable(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".oiv-write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, "writable"
    except OSError as exc:
        return False, f"not writable: {exc.strerror or exc}"


def run_startup_checks(
    *,
    data_dir: Path,
    database_health: Optional[dict[str, Any]],
    models_dir: Path,
    registry_status: Optional[dict[str, Any]] = None,
    engine_state: Optional[dict[str, Any]] = None,
) -> list[Check]:
    checks: list[Check] = []

    # 1) data directory
    data_ok, data_detail = _writable(Path(data_dir))
    checks.append(
        Check("data-directory", OK if data_ok else FAIL, str(data_dir) + " " + data_detail,
              code=None if data_ok else "data_dir_unwritable")
    )

    # 2) database
    if database_health is None:
        checks.append(Check("database", FAIL, "database is not initialised", code="database_unavailable"))
    elif not database_health.get("ok"):
        checks.append(
            Check("database", FAIL, str(database_health.get("error") or "quick_check failed"),
                  code="database_unhealthy", data=database_health)
        )
    else:
        checks.append(
            Check(
                "database",
                OK,
                f"schema v{database_health.get('schemaVersion')} · WAL={database_health.get('journalMode')} "
                f"· quick_check={database_health.get('quickCheck')}",
                data=database_health,
            )
        )

    # 3) input directory
    uploads = Path(data_dir) / "uploads"
    up_ok, up_detail = _writable(uploads)
    checks.append(
        Check("input-directory", OK if up_ok else FAIL, f"{uploads} {up_detail}",
              code=None if up_ok else "input_dir_unwritable")
    )

    # 4) model directory
    models_path = Path(models_dir)
    if not models_path.is_dir():
        checks.append(Check("model-directory", FAIL, f"{models_path} does not exist", code="models_dir_missing"))
    else:
        verified = models_path.is_dir()
        usable = (registry_status or {}).get("usable", [])
        problems = (registry_status or {}).get("problems", [])
        if usable:
            checks.append(
                Check("model-directory", OK, f"{len(usable)} verified model(s): {', '.join(usable)}",
                      data={"usable": usable, "problems": problems})
            )
        else:
            checks.append(
                Check(
                    "model-directory",
                    WARN,
                    "no usable model weights: " + ("; ".join(p.get("error") or p["status"] for p in problems) or "none found"),
                    code="no_usable_model",
                    data={"usable": usable, "problems": problems},
                )
            )

    # 5) vision engine
    if engine_state is None:
        checks.append(Check("vision-engine", WARN, "engine not initialised", code="engine_unavailable"))
    else:
        loaded = engine_state.get("state") == "loaded"
        checks.append(
            Check(
                "vision-engine",
                OK if loaded else WARN,
                f"{engine_state.get('state')} · model={engine_state.get('modelId')} · backend={engine_state.get('backend')}",
                code=None if loaded else "engine_no_model",
                data={"warnings": engine_state.get("warnings", [])},
            )
        )

    # 6) log directory
    log_dir = Path(data_dir) / "logs"
    log_ok, log_detail = _writable(log_dir)
    checks.append(Check("log-directory", OK if log_ok else WARN, f"{log_dir} {log_detail}",
                        code=None if log_ok else "log_dir_unwritable"))

    # 7) disk space
    try:
        usage = shutil.disk_usage(Path(data_dir))
        free_mb = usage.free // (1024 * 1024)
        status = OK if usage.free >= 1024 * 1024 * 1024 else WARN
        checks.append(
            Check("disk-space", status, f"{free_mb} MiB free of {usage.total // (1024 * 1024)} MiB",
                  code=None if status == OK else "low_disk_space", data={"freeBytes": usage.free, "totalBytes": usage.total})
        )
    except OSError as exc:
        checks.append(Check("disk-space", WARN, f"cannot read disk usage: {exc}", code="disk_unknown"))

    # 8) process permissions on the model files
    if models_path.is_dir():
        readable = [p.name for p in models_path.glob("*.onnx") if p.is_file() and os.access(p, os.R_OK)]
        checks.append(
            Check("model-files-readable", OK if readable else WARN, f"{len(readable)} readable weight file(s)",
                  code=None if readable else "model_files_unreadable")
        )

    log_level = FAIL if any(c.status == FAIL for c in checks) else (WARN if any(c.status == WARN for c in checks) else OK)
    for check in checks:
        log_fn = logger.error if check.status == FAIL else (logger.warning if check.status == WARN else logger.info)
        log_fn("startup check %s: %s (%s)", check.name, check.status, check.detail,
               extra={"error_code": check.code})
    logger.info("startup checks completed: %s", log_level)
    return checks


def recheck_engine(checks: list[Check], engine_state: dict[str, Any]) -> list[Check]:
    """Refresh the vision-engine check after auto-load (used by diagnostics).

    Startup checks run before the model is loaded, so the engine is reported as
    ``unloaded`` there. The diagnostics endpoint re-evaluates it against the
    current engine state so a healthy service is not shown as degraded.
    """
    loaded = engine_state.get("state") == "loaded"
    refreshed: list[Check] = []
    for check in checks:
        if check.name != "vision-engine":
            refreshed.append(check)
            continue
        refreshed.append(
            Check(
                "vision-engine",
                OK if loaded else WARN,
                f"{engine_state.get('state')} · model={engine_state.get('modelId')} · "
                f"backend={engine_state.get('backend')}",
                code=None if loaded else "engine_no_model",
                data={"warnings": engine_state.get("warnings", [])},
            )
        )
    return refreshed


def overall_status(checks: list[Check]) -> str:
    if any(c.status == FAIL for c in checks):
        return FAIL
    if any(c.status == WARN for c in checks):
        return WARN
    return OK
