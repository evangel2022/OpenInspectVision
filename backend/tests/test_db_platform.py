"""Persistence infrastructure tests: schema, migrations, restart, error handling.

OIV-003 §六.1, §六.2, §六.3, §六.8, §六.9.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from openinspect.db import migrations
from openinspect.db.database import Database, DatabaseError, DatabaseLockedError, MigrationError
from openinspect.db.services import BusinessService, DetectionEventPolicy


# --------------------------------------------------------------- §六.1 init
def test_database_initialises_with_schema_and_wal(db_path: Path) -> None:
    database = Database(db_path)
    database.initialise()
    try:
        health = database.health()
        assert health["ok"] is True
        assert health["journalMode"] == "wal"
        assert health["schemaVersion"] == migrations.LATEST_VERSION
        assert set(health["tables"]) == {
            "inspection_tasks",
            "inspection_runs",
            "inspection_events",
            "model_records",
            "event_evidence",
        }
        assert health["quickCheck"] == "ok"
        assert Path(health["path"]).is_file()
    finally:
        database.close()


def test_foreign_keys_and_constraints_are_enforced(db: Database) -> None:
    with pytest.raises(DatabaseError):
        db.execute_safe(
            "INSERT INTO inspection_tasks (id, code, name, status, configuration, created_at, updated_at, provenance) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ("t1", "INS-9999", "bad status", "nonsense", "{}", "now", "now", "manual"),
        )
    with pytest.raises(DatabaseError):
        db.execute_safe(
            "INSERT INTO inspection_runs (id, task_id, status, start_time) VALUES (?,?,?,?)",
            ("r1", "missing-task", "running", "now"),
        )


# ------------------------------------------------------------- §六.2 migrate
def test_migrations_are_idempotent_and_preserve_data(db_path: Path) -> None:
    first = Database(db_path)
    first.initialise()
    first.execute_safe(
        "INSERT INTO inspection_tasks (id, code, name, status, configuration, created_at, updated_at, provenance) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("task-keep", "INS-0001", "survives migration", "scheduled", "{}", "2026-01-01T00:00:00+08:00",
         "2026-01-01T00:00:00+08:00", "manual"),
    )
    first.close()

    second = Database(db_path)
    second.initialise()  # re-run over an up-to-date database
    second.initialise()
    try:
        assert second.health()["schemaVersion"] == migrations.LATEST_VERSION
        assert second.scalar("SELECT name FROM inspection_tasks WHERE id = 'task-keep'") == "survives migration"
        # Re-running apply_pending explicitly is a no-op
        conn = second.connection
        assert migrations.apply_pending(conn) == []
    finally:
        second.close()


def test_failed_migration_rolls_back_and_leaves_version_unchanged(db_path: Path) -> None:
    database = Database(db_path)
    database.initialise()
    try:
        conn = database.connection
        broken = migrations.Migration(
            version=migrations.LATEST_VERSION + 1,
            description="intentionally broken",
            statements=("CREATE TABLE ok_table (id INTEGER)", "THIS IS NOT SQL"),
        )
        original = migrations.MIGRATIONS
        migrations.MIGRATIONS = (*original, broken)
        try:
            with pytest.raises(sqlite3.Error):
                migrations.apply_pending(conn)
        finally:
            migrations.MIGRATIONS = original
        assert migrations.current_version(conn) == migrations.LATEST_VERSION
        # the partially applied DDL was rolled back with the transaction
        assert conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name = 'ok_table'"
        ).fetchone()[0] == 0
    finally:
        database.close()


# -------------------------------------------------------- §六.3 restart data
def test_data_survives_application_restart(db_path: Path) -> None:
    db1 = Database(db_path)
    db1.initialise()
    svc1 = BusinessService(db1, event_policy=DetectionEventPolicy(min_interval_sec=0.0))
    task = svc1.tasks.create(name="Restart survives", description="persisted before restart")
    event = svc1.events.create_manual(severity="major", category="safety", description="manual finding")
    db1.close()

    db2 = Database(db_path)
    db2.initialise()
    svc2 = BusinessService(db2)
    try:
        restored = svc2.tasks.get(task.id)
        assert restored.name == "Restart survives"
        assert restored.code == task.code
        events, total = svc2.events.list()
        assert total == 1 and events[0].id == event.id
        assert events[0].provenance == "manual"
    finally:
        db2.close()


# ------------------------------------------- §六.9 no false resume on restart
def test_restart_marks_active_task_and_run_interrupted(db_path: Path) -> None:
    db1 = Database(db_path)
    db1.initialise()
    svc1 = BusinessService(db1, event_policy=DetectionEventPolicy(min_interval_sec=0.0))
    task = svc1.tasks.create(name="Will be interrupted")
    run = svc1.runs.start_run(
        task_id=task.id, session_id="sess-1", source_id="src-1", source_name="clip.mp4", model_id="m", backend="cpu"
    )
    svc1.tasks.mark_running(task.id, run_id=run.id)
    db1.close()  # simulate a crash / shutdown with the task still active

    db2 = Database(db_path)
    db2.initialise()
    svc2 = BusinessService(db2)
    try:
        report = svc2.recover()
        assert task.code in report.interrupted_tasks
        assert run.id in report.interrupted_runs
        recovered_task = svc2.tasks.get(task.id)
        assert recovered_task.status == "interrupted"
        assert svc2.tasks.active() is None
        recovered_run = svc2.runs.get(run.id)
        assert recovered_run.status == "interrupted"
        assert "restarted" in (recovered_run.error_summary or "")
        assert svc2.runs.open_runs() == []
        # recovery is idempotent
        again = svc2.recover()
        assert again.interrupted_tasks == [] and again.interrupted_runs == []
    finally:
        db2.close()


# ---------------------------------------------------- §六.8 error handling
def test_database_unavailable_path_reports_typed_error(tmp_path: Path) -> None:
    target = tmp_path / "as-a-directory"
    target.mkdir()
    database = Database(target)  # a directory cannot be opened as a SQLite file
    with pytest.raises(DatabaseError):
        database.initialise()


def test_parameterised_queries_resist_injection(db: Database) -> None:
    svc = BusinessService(db)
    task = svc.tasks.create(name="Robert'); DROP TABLE inspection_tasks;--")
    assert svc.tasks.get(task.id).name.startswith("Robert")
    # the table still exists and the payload was stored as data
    assert db.scalar("SELECT COUNT(*) FROM inspection_tasks") == 1
    results, total = svc.tasks.list(query="DROP TABLE")
    assert total == 1 and results[0].id == task.id


def test_concurrent_writers_serialise_instead_of_corrupting(db: Database) -> None:
    svc = BusinessService(db)
    errors: list[Exception] = []

    def worker(index: int) -> None:
        try:
            for n in range(5):
                svc.events.create_manual(
                    severity="minor", category="concurrency", description=f"thread {index} item {n}"
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert db.scalar("SELECT COUNT(*) FROM inspection_events") == 20
    assert db.health()["quickCheck"] == "ok"
