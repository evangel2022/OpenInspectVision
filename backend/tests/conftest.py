"""Shared pytest fixtures for the edge service test-suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

MODELS_DIR = ROOT / "backend" / "models"
SAMPLE_IMAGES = ROOT / "assets" / "vision" / "samples_synthetic"
HAVE_MODEL = (MODELS_DIR / "ssd_mobilenet_v1.onnx").is_file()
HAVE_SAMPLE = any(SAMPLE_IMAGES.glob("*.png"))

requires_model = pytest.mark.skipif(not HAVE_MODEL, reason="model weights not present (run scripts/fetch_models.py)")
requires_sample = pytest.mark.skipif(not HAVE_SAMPLE, reason="synthetic demo scenes not present (run scripts/make_synthetic_assets.py)")


# --------------------------------------------------------------------------- #
# Phase 3 persistence fixtures: every test gets its own real SQLite database
# (real migrations, real SQL, no mocked repositories).
# --------------------------------------------------------------------------- #
from openinspect.db.database import Database  # noqa: E402
from openinspect.db.services import BusinessService, DetectionEventPolicy  # noqa: E402


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "openinspect-test.db"


@pytest.fixture()
def db(db_path: Path):
    database = Database(db_path)
    database.initialise()
    yield database
    database.close()


@pytest.fixture()
def service(db: Database):
    return BusinessService(db, event_policy=DetectionEventPolicy(min_interval_sec=0.0, max_per_frame=3))


@pytest.fixture()
def fast_policy_interval() -> float:
    return 30.0


# --------------------------------------------------------------------------- #
# Vision fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def sample_image_path() -> Path:
    files = sorted(SAMPLE_IMAGES.glob("*.png"))
    if not files:
        pytest.skip("demo images not present")
    return files[0]
