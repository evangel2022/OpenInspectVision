"""Runtime configuration (pydantic-settings).

All values can be overridden through environment variables prefixed with
``OIV_`` (e.g. ``OIV_PORT=8123``). Defaults are offline-safe.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OIV_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    version: str = "0.1.0"
    product_name: str = "OpenInspect Vision"
    api_prefix: str = "/api/v1"

    # Runtime data root (SQLite database, evidence, uploads). Never contains
    # source; safe to delete.
    data_dir: Path = PROJECT_ROOT / "backend" / "data"

    # Built frontend (served by the edge service when present).
    static_dir: Path = PROJECT_ROOT / "frontend" / "dist"

    # Model weights directory (override with OIV_MODELS_DIR).
    models_dir: Path | None = None

    # CORS is only needed for the Vite dev server origin; production is
    # same-origin so this stays empty.
    cors_origins: list[str] = []

    # Inference thread budget: keep the UI/WebSocket loop and the OS scheduler
    # responsive instead of saturating every core (measured on 20 threads:
    # 18 threads = 120 ms vs 8 threads = 16 ms per frame).
    inference_threads: int | None = None

    # Live stream frame encoder: "h264" | "jpeg"
    stream_codec: str = "h264"

    # ---------------------------------------------------------------- Phase 3
    # SQLite database location. Defaults to <data_dir>/openinspect.db; override
    # with OIV_DATABASE_PATH (a path) or OIV_DATA_DIR (the whole data folder).
    database_path: Path | None = None

    # Detection → inspection-event policy (only real inference, never per frame).
    events_min_confidence: float = 0.60
    events_min_interval_sec: float = 30.0
    events_max_per_frame: int = 2

    # Seed demo inspection data on first start (all records provenance=simulation).
    seed_demo_data: bool = False

    # ---------------------------------------------------------------- Phase 4
    # Log level (DEBUG/INFO/WARNING/ERROR); file logging rotates at 5 MiB x 5.
    log_level: str = "INFO"

    def resolved_database_path(self) -> Path:
        if self.database_path is not None:
            return Path(self.database_path)
        return Path(self.data_dir) / "openinspect.db"


settings = Settings()
