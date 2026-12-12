"""Phase 4 P0-3: model registry persistence + integrity verification (OIV-004 §二.3).

Uses the real catalog with the real weights, plus deliberately corrupted copies
(truncated / modified bytes) and a temp model directory to prove that a
compromised weight file can never be reported as usable.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from openinspect.db.database import Database
from openinspect.db.repositories.models import ModelRepository
from openinspect.db.services.model_registry import ModelRegistryService
from openinspect.vision.catalog import ModelCatalog

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / "backend" / "models"
REAL_MODEL = MODELS_DIR / "ssd_mobilenet_v1.onnx"

requires_model = pytest.mark.skipif(not REAL_MODEL.is_file(), reason="model weights not present")


@pytest.fixture()
def tmp_models(tmp_path: Path) -> Path:
    target = tmp_path / "models"
    target.mkdir()
    return target


@pytest.fixture()
def registry(tmp_models: Path, tmp_path: Path):
    db = Database(tmp_path / "registry.db")
    db.initialise()
    service = ModelRegistryService(db, ModelCatalog(tmp_models), ModelRepository(db))
    yield service
    db.close()


def copy_model(suffix: str = ".onnx") -> Path:  # noqa: ANN001
    dest_name = f"ssd_mobilenet_v1{suffix}"
    return dest_name


# ------------------------------------------------------------------ real file
@requires_model
def test_real_model_is_verified_persisted_and_usable(tmp_models: Path, registry) -> None:  # noqa: ANN001
    shutil.copy2(REAL_MODEL, tmp_models / "ssd_mobilenet_v1.onnx")
    results = registry.verify_all()
    record = next(r["record"] for r in results if r["record"].id == "ssd-mobilenet-v1-coco")
    assert record.status == "present"
    assert record.integrity_ok is True
    assert record.license_ok is True
    assert record.usable is True
    assert record.sha256 == "b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058"
    # Persisted (not just in memory)
    stored = registry.repo.get("ssd-mobilenet-v1-coco")
    assert stored is not None and stored.integrity_ok is True
    assert registry.usable("ssd-mobilenet-v1-coco") is True


@requires_model
def test_hash_mismatch_is_detected_and_blocks_use(tmp_models: Path, registry) -> None:  # noqa: ANN001
    target = tmp_models / "ssd_mobilenet_v1.onnx"
    data = bytearray(REAL_MODEL.read_bytes())
    data[-1] = (data[-1] + 1) % 256  # flip one byte: same size, different hash
    target.write_bytes(bytes(data))
    results = registry.verify_all()
    record = next(r["record"] for r in results if r["record"].id == "ssd-mobilenet-v1-coco")
    assert record.status == "mismatch"
    assert record.integrity_ok is False
    assert record.usable is False
    assert "sha256 mismatch" in (record.last_error or "")
    assert registry.usable("ssd-mobilenet-v1-coco") is False


@requires_model
def test_truncated_model_is_invalid(tmp_models: Path, registry) -> None:  # noqa: ANN001
    target = tmp_models / "ssd_mobilenet_v1.onnx"
    target.write_bytes(REAL_MODEL.read_bytes()[: 1024 * 512])
    registry.verify_all()
    record = registry.repo.get("ssd-mobilenet-v1-coco")
    assert record is not None
    assert record.status in ("mismatch", "invalid")
    assert record.usable is False


def test_missing_model_is_reported_not_faked(registry) -> None:  # noqa: ANN001
    registry.verify_all()
    record = registry.repo.get("ssd-mobilenet-v1-coco")
    assert record is not None
    assert record.status == "missing"
    assert record.integrity_ok is False
    assert record.usable is False
    assert registry.usable("ssd-mobilenet-v1-coco") is False
    problems = registry.summary()["problems"]
    assert any(p["id"] == "ssd-mobilenet-v1-coco" for p in problems)


def test_user_supplied_slot_is_never_usable_without_license_review(registry) -> None:  # noqa: ANN001
    registry.verify_all()
    record = registry.repo.get("user-ssd-export")
    assert record is not None
    assert record.license_ok is False
    assert record.usable is False


@requires_model
def test_verification_is_recorded_with_timestamps(tmp_models: Path, registry) -> None:  # noqa: ANN001
    shutil.copy2(REAL_MODEL, tmp_models / "ssd_mobilenet_v1.onnx")
    registry.verify_all()
    record = registry.repo.get("ssd-mobilenet-v1-coco")
    assert record is not None
    assert record.last_verified_at
    assert record.size_bytes == REAL_MODEL.stat().st_size
    assert record.verification["actualSha256"] == record.sha256
    assert record.verification["expectedSha256"] == record.sha256


@requires_model
def test_load_state_is_recorded_but_never_restored_as_loaded(tmp_models: Path, registry) -> None:  # noqa: ANN001
    shutil.copy2(REAL_MODEL, tmp_models / "ssd_mobilenet_v1.onnx")
    registry.verify_all()
    registry.mark_loaded("ssd-mobilenet-v1-coco")
    loaded = registry.repo.get("ssd-mobilenet-v1-coco")
    assert loaded is not None and loaded.last_loaded_at
    db_path = registry.db.path
    registry.db.close()
    # A "restart": re-open the same database and re-verify.
    from openinspect.db.database import Database as DB

    db2 = DB(db_path)
    db2.initialise()
    reg2 = ModelRegistryService(db2, ModelCatalog(tmp_models), ModelRepository(db2))
    reg2.verify_all()
    record = reg2.repo.get("ssd-mobilenet-v1-coco")
    assert record is not None
    # Loaded state history is kept for reporting, but usability comes from verification.
    assert record.last_loaded_at
    assert record.status == "present" and record.usable is True
    db2.close()


def test_registry_schema_migration_is_additive(db_path_unused=None) -> None:  # noqa: ANN001, ANN202
    """v2 columns exist on a fresh database and the table survives re-init."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "schema.db"
        db = Database(path)
        db.initialise()
        columns = {row["name"] for row in db.query("PRAGMA table_info(model_records)")}
        assert {
            "source_url",
            "status",
            "integrity_ok",
            "license_ok",
            "size_bytes",
            "last_verified_at",
            "last_loaded_at",
            "last_error",
            "verification",
        } <= columns
        assert int(db.scalar("PRAGMA user_version")) >= 2
        db.close()
        db2 = Database(path)
        db2.initialise()
        assert int(db2.scalar("PRAGMA user_version")) >= 2
        db2.close()
