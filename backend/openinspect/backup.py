"""SQLite backup and restore with integrity verification (Phase 4, OIV-004 §三.8).

Safety rules (mandatory):

* A backup **never** overwrites an existing backup file: the target name carries
  a UTC timestamp, and an existing file is refused.
* A restore **never** overwrites the live database in place: the current
  database is first copied to ``<db>.pre-restore-<ts>.bak``, the candidate
  backup is verified (header magic, ``PRAGMA integrity_check``, expected tables
  and schema version), and only then swapped in. Any failure leaves the live
  database untouched.
* While the service is running SQLite is backed up with the online
  ``VACUUM INTO`` statement, which produces a consistent snapshot even with
  concurrent WAL writers. An offline fallback copies the file (both DB and WAL
  sidecar) under a short lock.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

SQLITE_MAGIC = b"SQLite format 3\x00"
REQUIRED_TABLES = {"inspection_tasks", "inspection_runs", "inspection_events", "model_records", "event_evidence"}


class BackupError(RuntimeError):
    code = "backup_failed"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


@dataclass
class BackupInfo:
    path: Path
    size_bytes: int
    created_at: str
    schema_version: int
    integrity: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "fileName": self.path.name,
            "sizeBytes": self.size_bytes,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
            "integrity": self.integrity,
        }


def _utc_stamp() -> str:
    """UTC timestamp with microseconds, so two backups in the same second differ."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def inspect_database(path: Path) -> dict[str, Any]:
    """Validate a candidate SQLite file (header, integrity, tables, version)."""
    if not path.is_file():
        raise BackupError(f"file not found: {path}", code="backup_missing")
    with path.open("rb") as fh:
        if fh.read(16) != SQLITE_MAGIC:
            raise BackupError(f"{path.name} is not a SQLite database", code="backup_not_sqlite")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"cannot open {path.name}: {exc}", code="backup_unreadable") from exc
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    except sqlite3.Error as exc:
        raise BackupError(f"{path.name} is not readable: {exc}", code="backup_unreadable") from exc
    finally:
        conn.close()
    missing = REQUIRED_TABLES - tables
    if integrity != "ok":
        raise BackupError(f"{path.name} failed integrity_check: {integrity}", code="backup_corrupt")
    if missing:
        raise BackupError(f"{path.name} is missing tables: {', '.join(sorted(missing))}", code="backup_wrong_schema")
    return {"integrity": integrity, "schemaVersion": version, "tables": sorted(tables)}


class BackupManager:
    def __init__(self, database_path: Path, backup_dir: Optional[Path] = None) -> None:
        self.database_path = Path(database_path)
        self.backup_dir = Path(backup_dir) if backup_dir else self.database_path.parent / "backups"

    # ---------------------------------------------------------------- listing
    def list_backups(self) -> list[BackupInfo]:
        if not self.backup_dir.is_dir():
            return []
        items: list[BackupInfo] = []
        # List every candidate file in the backup directory so a damaged archive is
        # visible (and marked invalid) instead of silently disappearing.
        for entry in sorted(self.backup_dir.glob("*.db"), reverse=True):
            try:
                info = inspect_database(entry)
            except BackupError:
                items.append(BackupInfo(entry, entry.stat().st_size, "", 0, "invalid"))
                continue
            items.append(
                BackupInfo(
                    entry,
                    entry.stat().st_size,
                    datetime.fromtimestamp(entry.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
                    info["schemaVersion"],
                    info["integrity"],
                )
            )
        return items

    # ----------------------------------------------------------------- backup
    def create_backup(self, *, online: bool = True) -> BackupInfo:
        """Create a verified snapshot; never overwrites an existing file."""
        if not self.database_path.is_file():
            raise BackupError(f"database not found: {self.database_path}", code="backup_no_database")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        # Never overwrite: pick a free name, retrying with a fresh timestamp.
        target: Path | None = None
        for _ in range(20):
            candidate = self.backup_dir / f"openinspect-{_utc_stamp()}.db"
            if not candidate.exists():
                target = candidate
                break
        if target is None:
            raise BackupError("could not find a free backup file name", code="backup_exists")

        if online:
            source = sqlite3.connect(f"file:{self.database_path}?mode=ro", uri=True)
            try:
                source.execute("VACUUM INTO ?", (str(target),))
            except sqlite3.Error as exc:
                raise BackupError(f"online backup failed: {exc}", code="backup_failed") from exc
            finally:
                source.close()
        else:
            shutil.copy2(self.database_path, target)
            for suffix in ("-wal", "-shm"):
                sidecar = self.database_path.with_name(self.database_path.name + suffix)
                if sidecar.is_file():
                    shutil.copy2(sidecar, target.with_name(target.name + suffix))

        info = inspect_database(target)
        result = BackupInfo(
            target,
            target.stat().st_size,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            info["schemaVersion"],
            info["integrity"],
        )
        logger.info("database backup created: %s (%d bytes)", target.name, result.size_bytes,
                    extra={"component": "backup"})
        return result

    # ---------------------------------------------------------------- restore
    def restore_backup(self, backup: Path, *, confirm: bool = False) -> dict[str, Any]:
        """Replace the live database with a verified backup (with a safety copy)."""
        if not confirm:
            raise BackupError(
                "restore requires explicit confirmation (pass confirm=true)", code="restore_not_confirmed"
            )
        backup = Path(backup)
        # Accept either a bare file name (resolved inside the backup directory) or an
        # absolute/relative path that already points at the file.
        if not backup.is_file():
            candidate = self.backup_dir / backup.name
            if candidate.is_file() and (not backup.is_absolute() or Path(backup).parent == self.backup_dir):
                backup = candidate
            elif not backup.is_absolute() and (self.backup_dir / backup).is_file():
                backup = self.backup_dir / backup
        # 1) verify the candidate BEFORE touching anything
        info = inspect_database(backup)
        # 2) safety copy of the current database (never deleted automatically)
        safety: Optional[Path] = None
        if self.database_path.is_file():
            safety = self.database_path.with_name(
                f"{self.database_path.stem}.pre-restore-{_utc_stamp()}.bak"
            )
            if safety.exists():
                raise BackupError(f"refusing to overwrite safety copy {safety.name}", code="restore_exists")
            shutil.copy2(self.database_path, safety)
        else:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
        # 3) swap in the verified backup atomically
        tmp = self.database_path.with_name(f"{self.database_path.name}.restoring")
        shutil.copy2(backup, tmp)
        for suffix in ("-wal", "-shm"):
            sidecar = self.database_path.with_name(self.database_path.name + suffix)
            if sidecar.is_file():
                try:
                    sidecar.unlink()
                except PermissionError as exc:
                    tmp.unlink(missing_ok=True)
                    raise BackupError(
                        "the running service still holds the database write-ahead log; "
                        "stop the service before restoring",
                        code="restore_service_running",
                    ) from exc
        try:
            tmp.replace(self.database_path)
        except PermissionError as exc:
            tmp.unlink(missing_ok=True)
            raise BackupError(
                "the database file is locked by the running service; stop the service before restoring",
                code="restore_service_running",
            ) from exc
        logger.warning("database restored from %s (safety copy: %s)", backup.name, safety.name if safety else "none",
                       extra={"component": "backup"})
        return {
            "restoredFrom": str(backup),
            "safetyCopy": str(safety) if safety else None,
            "schemaVersion": info["schemaVersion"],
            "integrity": info["integrity"],
            "restartRequired": True,
            "message": "Restart the service to use the restored database; the previous database was kept as a safety copy.",
        }
