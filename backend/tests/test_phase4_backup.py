"""Phase 4: database backup / restore safety (OIV-004 §三.8).

Every test uses real SQLite files. The critical properties:

* a backup never overwrites an existing file,
* a restore never overwrites the live database without a safety copy,
* a corrupt / foreign file is rejected before anything is touched,
* restoring a verified backup reproduces the exact record set.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from openinspect.backup import BackupError, BackupManager, inspect_database
from openinspect.db.database import Database
from openinspect.db.services import BusinessService, DetectionEventPolicy


@pytest.fixture()
def live_db(tmp_path: Path) -> Path:
    path = tmp_path / "openinspect.db"
    db = Database(path)
    db.initialise()
    service = BusinessService(db, event_policy=DetectionEventPolicy(min_interval_sec=0.0))
    service.tasks.create(name="backup fixture task")
    service.events.create_manual(severity="major", category="safety", description="fixture event")
    db.close()
    return path


def test_backup_creates_a_verified_snapshot(live_db: Path, tmp_path: Path) -> None:
    manager = BackupManager(live_db)
    info = manager.create_backup()
    assert info.path.is_file()
    assert info.integrity == "ok"
    assert info.schema_version >= 1
    assert info.size_bytes > 0
    # Snapshot contains the records.
    conn = sqlite3.connect(f"file:{info.path}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM inspection_tasks").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM inspection_events").fetchone()[0] == 1
    finally:
        conn.close()


def test_backup_never_overwrites_an_existing_file(live_db: Path, tmp_path: Path) -> None:
    manager = BackupManager(live_db)
    first = manager.create_backup()
    # Even with a frozen clock, the manager must pick a new name instead of
    # overwriting (20 retries, then an explicit error).
    import openinspect.backup as backup_module

    original = backup_module._utc_stamp
    backup_module._utc_stamp = lambda: first.path.stem.replace("openinspect-", "")  # type: ignore[assignment]
    try:
        with pytest.raises(BackupError) as exc:
            manager.create_backup()
        assert exc.value.code == "backup_exists"
        # The original backup is untouched and still valid.
        assert first.path.is_file()
        assert inspect_database(first.path)["integrity"] == "ok"
    finally:
        backup_module._utc_stamp = original  # type: ignore[assignment]


def test_backups_in_the_same_second_do_not_collide(live_db: Path) -> None:
    manager = BackupManager(live_db)
    first = manager.create_backup()
    second = manager.create_backup()
    third = manager.create_backup()
    assert len({first.path, second.path, third.path}) == 3
    assert all(p.is_file() for p in (first.path, second.path, third.path))


def test_restore_requires_confirmation(live_db: Path) -> None:
    manager = BackupManager(live_db)
    backup = manager.create_backup()
    with pytest.raises(BackupError) as exc:
        manager.restore_backup(backup.path)
    assert exc.value.code == "restore_not_confirmed"
    # Live database untouched.
    assert inspect_database(live_db)["integrity"] == "ok"


def test_restore_roundtrip_preserves_records(live_db: Path) -> None:
    manager = BackupManager(live_db)
    backup = manager.create_backup()

    # Mutate the live database after the backup.
    db = Database(live_db)
    db.initialise()
    service = BusinessService(db, event_policy=DetectionEventPolicy(min_interval_sec=0.0))
    service.tasks.create(name="after backup")
    assert db.scalar("SELECT COUNT(*) FROM inspection_tasks") == 2
    db.close()

    result = manager.restore_backup(backup.path, confirm=True)
    assert result["restartRequired"] is True
    assert result["safetyCopy"] and Path(result["safetyCopy"]).is_file()

    db2 = Database(live_db)
    db2.initialise()
    try:
        assert db2.scalar("SELECT COUNT(*) FROM inspection_tasks") == 1
        assert db2.health()["ok"] is True
    finally:
        db2.close()


def test_restore_keeps_a_safety_copy_of_the_current_database(live_db: Path) -> None:
    manager = BackupManager(live_db)
    backup = manager.create_backup()
    db = Database(live_db)
    db.initialise()
    BusinessService(db).tasks.create(name="only in live db")
    db.close()
    result = manager.restore_backup(backup.path, confirm=True)
    safety = Path(result["safetyCopy"])
    assert safety.is_file()
    conn = sqlite3.connect(f"file:{safety}?mode=ro", uri=True)
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM inspection_tasks").fetchall()}
    finally:
        conn.close()
    assert "only in live db" in names  # the pre-restore state is recoverable


def test_corrupt_backup_is_rejected_before_restore(live_db: Path, tmp_path: Path) -> None:
    manager = BackupManager(live_db)
    backup = manager.create_backup()
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"this is definitely not a sqlite database" * 50)
    with pytest.raises(BackupError) as exc:
        manager.restore_backup(corrupt, confirm=True)
    assert exc.value.code == "backup_not_sqlite"
    # The live database still works.
    assert inspect_database(live_db)["integrity"] == "ok"


def test_backup_with_missing_tables_is_rejected(live_db: Path, tmp_path: Path) -> None:
    foreign = tmp_path / "foreign.db"
    conn = sqlite3.connect(foreign)
    conn.execute("CREATE TABLE unrelated (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(BackupError) as exc:
        inspect_database(foreign)
    assert exc.value.code == "backup_wrong_schema"


def test_missing_database_reports_clear_error(tmp_path: Path) -> None:
    manager = BackupManager(tmp_path / "does-not-exist.db")
    with pytest.raises(BackupError) as exc:
        manager.create_backup()
    assert exc.value.code == "backup_no_database"


def test_backup_listing_reports_integrity(live_db: Path) -> None:
    manager = BackupManager(live_db)
    good = manager.create_backup()
    (manager.backup_dir / "broken.db").write_bytes(b"nonsense")
    listing = manager.list_backups()
    names = {item.path.name: item for item in listing}
    assert names[good.path.name].integrity == "ok"
    assert names["broken.db"].integrity == "invalid"
