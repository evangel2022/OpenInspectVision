"""Versioned SQLite schema migrations.

Each migration is a ``(version, description, statements)`` tuple. Versions are
recorded in ``PRAGMA user_version``; every migration runs inside its own
transaction (DDL is transactional in SQLite) and is rolled back on failure, so a
failed upgrade leaves the database at the previous version rather than in an
unknown state.

Rules:
* Migrations are append-only. Never edit an applied migration — add a new one.
* Repositories work against the latest schema version only.
* Running the migrations again on an up-to-date database is a no-op.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Migration:
    version: int
    description: str
    statements: tuple[str, ...]


# --------------------------------------------------------------------------- #
# v1 — Phase 3 business core: tasks, runs, events, models, evidence.
# --------------------------------------------------------------------------- #
_MIGRATION_1 = Migration(
    version=1,
    description="inspection tasks, runs, events, model records, evidence",
    statements=(
        # ---------------------------------------------------------- tasks
        """
        CREATE TABLE IF NOT EXISTS inspection_tasks (
            id              TEXT PRIMARY KEY,
            code            TEXT NOT NULL UNIQUE,
            name            TEXT NOT NULL CHECK (length(trim(name)) > 0),
            description     TEXT NOT NULL DEFAULT '',
            source_id       TEXT,
            model_id        TEXT,
            status          TEXT NOT NULL DEFAULT 'scheduled'
                            CHECK (status IN ('scheduled','running','paused','completed','interrupted','failed','cancelled')),
            configuration   TEXT NOT NULL DEFAULT '{}',
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL,
            started_at      TEXT,
            completed_at    TEXT,
            current_run_id  TEXT,
            operator        TEXT NOT NULL DEFAULT 'local',
            provenance      TEXT NOT NULL DEFAULT 'manual'
                            CHECK (provenance IN ('manual','model_inference','simulation'))
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_tasks_status ON inspection_tasks(status)",
        "CREATE INDEX IF NOT EXISTS idx_tasks_created ON inspection_tasks(created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_tasks_source ON inspection_tasks(source_id)",
        # ----------------------------------------------------------- runs
        """
        CREATE TABLE IF NOT EXISTS inspection_runs (
            id                  TEXT PRIMARY KEY,
            task_id             TEXT NOT NULL REFERENCES inspection_tasks(id) ON DELETE CASCADE,
            session_id          TEXT UNIQUE,
            source_id           TEXT,
            source_name         TEXT,
            model_id            TEXT,
            backend             TEXT,
            status              TEXT NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running','paused','completed','stopped','interrupted','failed')),
            start_time          TEXT NOT NULL,
            end_time            TEXT,
            elapsed_seconds     REAL,
            processed_frames    INTEGER NOT NULL DEFAULT 0,
            dropped_frames      INTEGER NOT NULL DEFAULT 0,
            failed_frames       INTEGER NOT NULL DEFAULT 0,
            average_fps         REAL,
            p50_latency_ms      REAL,
            p95_latency_ms      REAL,
            p95_e2e_ms          REAL,
            model_load_ms       REAL,
            events_total        INTEGER NOT NULL DEFAULT 0,
            events_open         INTEGER NOT NULL DEFAULT 0,
            events_by_severity  TEXT NOT NULL DEFAULT '{}',
            result_summary      TEXT NOT NULL DEFAULT '{}',
            error_summary       TEXT,
            provenance          TEXT NOT NULL DEFAULT 'model_inference'
                                CHECK (provenance IN ('manual','model_inference','simulation'))
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_runs_task ON inspection_runs(task_id, start_time DESC)",
        "CREATE INDEX IF NOT EXISTS idx_runs_status ON inspection_runs(status)",
        "CREATE INDEX IF NOT EXISTS idx_runs_start ON inspection_runs(start_time DESC)",
        # --------------------------------------------------------- events
        """
        CREATE TABLE IF NOT EXISTS inspection_events (
            id                  TEXT PRIMARY KEY,
            code                TEXT NOT NULL UNIQUE,
            task_id             TEXT REFERENCES inspection_tasks(id) ON DELETE SET NULL,
            run_id              TEXT REFERENCES inspection_runs(id) ON DELETE SET NULL,
            event_type          TEXT NOT NULL,
            severity            TEXT NOT NULL CHECK (severity IN ('critical','major','minor','info')),
            category            TEXT NOT NULL DEFAULT 'object-detection',
            confidence          REAL CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
            description         TEXT NOT NULL DEFAULT '',
            source_id           TEXT,
            source_name         TEXT,
            frame_id            INTEGER,
            timestamp           TEXT NOT NULL,
            provenance          TEXT NOT NULL
                                CHECK (provenance IN ('model_inference','manual','simulation')),
            status              TEXT NOT NULL DEFAULT 'open'
                                CHECK (status IN ('open','acknowledged','resolved','false_positive')),
            dedupe_key          TEXT,
            acknowledged_at     TEXT,
            acknowledged_by     TEXT,
            resolved_at         TEXT,
            resolved_by         TEXT,
            resolution_note     TEXT,
            operator            TEXT,
            detections          TEXT NOT NULL DEFAULT '[]',
            created_at          TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_events_ts ON inspection_events(timestamp DESC)",
        "CREATE INDEX IF NOT EXISTS idx_events_status ON inspection_events(status, timestamp DESC)",
        "CREATE INDEX IF NOT EXISTS idx_events_severity ON inspection_events(severity)",
        "CREATE INDEX IF NOT EXISTS idx_events_task ON inspection_events(task_id)",
        "CREATE INDEX IF NOT EXISTS idx_events_run ON inspection_events(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_events_category ON inspection_events(category)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedupe ON inspection_events(dedupe_key, run_id) "
        "WHERE dedupe_key IS NOT NULL",
        # --------------------------------------------------------- models
        """
        CREATE TABLE IF NOT EXISTS model_records (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            version     TEXT NOT NULL,
            format      TEXT NOT NULL,
            model_path  TEXT NOT NULL,
            sha256      TEXT NOT NULL,
            license     TEXT NOT NULL,
            metadata    TEXT NOT NULL DEFAULT '{}',
            created_at  TEXT NOT NULL
        )
        """,
        # ------------------------------------------------------- evidence
        """
        CREATE TABLE IF NOT EXISTS event_evidence (
            id          TEXT PRIMARY KEY,
            event_id    TEXT NOT NULL REFERENCES inspection_events(id) ON DELETE CASCADE,
            kind        TEXT NOT NULL CHECK (kind IN ('image','clip','frame')),
            mime        TEXT NOT NULL,
            path        TEXT NOT NULL,
            width       INTEGER,
            height      INTEGER,
            size_bytes  INTEGER,
            caption     TEXT NOT NULL DEFAULT '',
            created_at  TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_evidence_event ON event_evidence(event_id)",
    ),
)

# --------------------------------------------------------------------------- #
# v2 — Phase 4: model registry verification state (OIV-004 P0-3).
# Additive only: existing rows keep working; new columns default to "unknown".
# --------------------------------------------------------------------------- #
_MIGRATION_2 = Migration(
    version=2,
    description="model registry verification state (integrity, license, load status)",
    statements=(
        "ALTER TABLE model_records ADD COLUMN source_url TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE model_records ADD COLUMN status TEXT NOT NULL DEFAULT 'unverified'",
        "ALTER TABLE model_records ADD COLUMN integrity_ok INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE model_records ADD COLUMN license_ok INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE model_records ADD COLUMN size_bytes INTEGER",
        "ALTER TABLE model_records ADD COLUMN last_verified_at TEXT",
        "ALTER TABLE model_records ADD COLUMN last_loaded_at TEXT",
        "ALTER TABLE model_records ADD COLUMN last_error TEXT",
        "ALTER TABLE model_records ADD COLUMN verification TEXT NOT NULL DEFAULT '{}'",
    ),
)

MIGRATIONS: tuple[Migration, ...] = (_MIGRATION_1, _MIGRATION_2)
LATEST_VERSION = MIGRATIONS[-1].version


def current_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def apply_pending(conn: sqlite3.Connection) -> list[int]:
    """Apply every migration newer than ``user_version``; returns applied versions."""
    applied: list[int] = []
    version = current_version(conn)
    for migration in MIGRATIONS:
        if migration.version <= version:
            continue
        logger.info("applying migration v%d: %s", migration.version, migration.description)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {migration.version:d}")
            conn.execute("COMMIT")
        except sqlite3.Error:
            conn.execute("ROLLBACK")
            raise
        applied.append(migration.version)
        version = migration.version
    return applied
