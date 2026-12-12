# Phase 3 — Persistence & Data Provenance Design

> Companion to `PHASE3_EXIT_REPORT.md` and `PHASE3_AUDIT.md`. Describes the SQLite schema, the
> migration policy, the service/repository layering and the provenance rules that keep real
> inference, manual entry and simulation data apart.

## 1. Storage layout

| Item | Location / value |
|---|---|
| Database file | `backend/data/openinspect.db` (configurable with `OIV_DATABASE_PATH` or `OIV_DATA_DIR`) |
| Journal mode | **WAL** (`PRAGMA journal_mode=WAL`), `synchronous=NORMAL`, `busy_timeout=5000` |
| Foreign keys | `PRAGMA foreign_keys=ON` — every dependent row references its parent |
| Schema version | `PRAGMA user_version`, currently **2** (v2 adds model-registry verification state) |
| Connections | one connection per thread, tracked so `Database.close()` releases all of them |
| Transactions | `BEGIN IMMEDIATE … COMMIT/ROLLBACK` per unit of work (`Database.transaction()`) |

The database never leaves the project data directory. High-frequency data (video frames, queue
contents, per-frame detections) is **not** persisted — only business events and per-run summaries.

## 2. Schema (migration v1)

```
inspection_tasks
  id TEXT PK · code TEXT UNIQUE (INS-0001) · name · description · source_id · model_id
  status CHECK(scheduled,running,paused,completed,interrupted,failed,cancelled)
  configuration JSON · created_at · updated_at · started_at · completed_at
  current_run_id · operator · provenance CHECK(manual,model_inference,simulation)
  indexes: status, created_at DESC, source_id

inspection_runs
  id TEXT PK · task_id FK→tasks ON DELETE CASCADE · session_id UNIQUE (engine session)
  source_id · source_name · model_id · backend
  status CHECK(running,paused,completed,stopped,interrupted,failed)
  start_time · end_time · elapsed_seconds
  processed_frames · dropped_frames · failed_frames
  average_fps · p50_latency_ms · p95_latency_ms · p95_e2e_ms · model_load_ms   ← all NULL-able
  events_total · events_open · events_by_severity JSON · result_summary JSON · error_summary
  provenance CHECK(manual,model_inference,simulation)
  indexes: task_id+start_time DESC, status, start_time DESC

inspection_events
  id TEXT PK · code TEXT UNIQUE (EVT-00001) · task_id FK→tasks SET NULL · run_id FK→runs SET NULL
  event_type · severity CHECK(critical,major,minor,info) · category
  confidence REAL CHECK(0..1) · description · source_id · source_name · frame_id
  timestamp · provenance CHECK(model_inference,manual,simulation)
  status CHECK(open,acknowledged,resolved,false_positive)
  dedupe_key · acknowledged_at/by · resolved_at/by · resolution_note · operator
  detections JSON · created_at
  UNIQUE INDEX (dedupe_key, run_id) WHERE dedupe_key IS NOT NULL  ← duplicate-event protection
  indexes: timestamp DESC, status+timestamp, severity, task_id, run_id, category

model_records
  id PK · name · version · format · model_path · sha256 · license · metadata JSON · created_at

event_evidence
  id PK · event_id FK→events CASCADE · kind(image|clip|frame) · mime · path
  width · height · size_bytes · caption · created_at
```

### 2.1 Migration policy

* Migrations are an **append-only** tuple list in `openinspect/db/migrations.py`
  (`(version, description, statements)`); each runs in its own transaction and bumps
  `PRAGMA user_version`.
* Re-running on an up-to-date database is a no-op (`apply_pending()` returns `[]`).
* A failing migration rolls back **both** its DDL and the version bump; tests assert that a partially
  applied migration leaves the database at the previous version with no stray tables.
* DDL is executed as written (no dynamic identifiers from user input); all *data* queries use
  `?` placeholders.

### 2.2 Migration v2 — model registry verification (Phase 4)

Additive columns on `model_records` (existing rows keep working, defaults keep them valid):

| Column | Type / default | Meaning |
|---|---|---|
| `source_url` | TEXT '' | Where the weights come from (licence audit trail) |
| `status` | TEXT 'unverified' | `present` \| `missing` \| `mismatch` \| `invalid` \| `unlicensed` \| `error` |
| `integrity_ok` | INTEGER 0 | SHA-256 matched the reviewed hash |
| `license_ok` | INTEGER 0 | licence reviewed for redistribution |
| `size_bytes` | INTEGER NULL | measured file size |
| `last_verified_at` | TEXT NULL | last verification timestamp |
| `last_loaded_at` | TEXT NULL | history only — **never** used to restore a loaded state |
| `last_error` | TEXT NULL | why the model is not usable |
| `verification` | TEXT '{}' | full evidence: paths, expected/actual hash, input size, producer |

A model is reported as usable only when `status='present'` **and** `integrity_ok=1` **and**
`license_ok=1`. Anything else is surfaced with its reason in `/api/v1/models/registry` and on the
Models page.

## 3. Layering

```
─────────────────────────────────────────────────────────────────────────────
 FastAPI router (routers/business.py)   validation, HTTP codes, envelopes,
                                        CSV/JSON export                    │
─────────────────────────────────────────────────────────────────────────────
 Services (db/services/*)               state machines, business rules,
                                        dedupe, run finalisation           │
─────────────────────────────────────────────────────────────────────────────
 Repositories (db/repositories/*)       parameterised SQL only, row↔entity
─────────────────────────────────────────────────────────────────────────────
 Database (db/database.py)              connection, pragmas, transactions,
                                        error mapping, migrations          │
─────────────────────────────────────────────────────────────────────────────
 SQLite file (WAL)                                                         │
```

* **Errors**: `BusinessError` subclasses (`NotFoundError` 404, `ConflictError` 409,
  `ValidationError` 422, plus `DatabaseError`/`DatabaseLockedError` 503) are rendered as
  `{"detail": {"code", "message"}}` so the UI can show a precise reason.
* **Atomic codes**: `INS-####` / `EVT-#####` are allocated *inside* the insert transaction
  (`Database.next_sequence`), so concurrent writers cannot mint the same code; a unique-constraint
  collision is retried a bounded number of times.
* **State machines** are enforced in SQL (`CHECK`) *and* in the service (compare-and-set
  `UPDATE … WHERE status IN (...)`), so two concurrent requests cannot both "start" a task.

## 4. Task lifecycle

```
scheduled ──start──▶ running ──pause──▶ paused ──resume──▶ running
    │                  │    │               │
    │                  │    └──stop──▶ completed
    │                  └──stop/cancel──▶ cancelled
    └──cancel──▶ cancelled
running/paused ──(service restart)──▶ interrupted ──start──▶ running (explicit operator action)
```

Restart recovery marks every `running`/`paused` task **and** its open run `interrupted`; the engine
session starts `idle`. Nothing is auto-resumed — the UI offers an explicit *Start*.

## 5. Detection → inspection event policy

Only **real inference** output feeds events (`provenance=model_inference`):

| Rule | Default | Meaning |
|---|---|---|
| `events_min_confidence` | 0.60 | lower-scored detections never become events |
| severity band | ≥0.90 critical · ≥0.80 major · ≥0.70 minor · else info | derived from the measured score |
| category | label-specific (`safety`, `traffic`, `object-detection`) | explainable mapping |
| `events_max_per_frame` | 2 | at most two events per processed frame |
| `events_min_interval_sec` | 30 s | per (run, label) debounce |
| `dedupe_key` | `run:label:severity` | at most one event per label per run (DB unique index) |

A 450-frame clip therefore produces a handful of events (measured: 2–9), not 450 — the requirement
that ordinary per-frame detections are not stored as inspection events.

## 6. Run summary: measured or null

Every numeric field of a run comes from the pipeline's own counters (`perf_counter` stage timings,
`frames_processed`, `frames_dropped`, FPS EMA) at finalisation time. Fields that could not be measured
are stored as `NULL` and also listed in `result_summary.unavailable`, e.g.:

```json
{ "measured": { "frames": true, "fps": true, "p95Latency": true, "p95EndToEnd": true },
  "unavailable": [] }
```

A late/duplicate `stop` on an already finalised run **never** overwrites measured values
(regression test: `test_engine_measured_stats_survive_a_session_restart`).

## 7. Provenance rules (binding across the stack)

| Provenance | Produced by | Persisted in |
|---|---|---|
| `model_inference` | the ONNX Runtime pipeline (via `BusinessListener.on_frame`) | events, runs |
| `manual` | an operator through `POST /events` (UI “Log finding”) | events |
| `simulation` | seeded demo data (`OIV_SEED_DEMO_DATA=1`) | events, tasks, runs |

The console renders a provenance badge for every record and filters by provenance
(`GET /events?provenance=`). Demo seeding is opt-in and refuses to run on a non-empty database.

## 8. Backup and restore (Phase 4)

The UI exposes it on *Models & Devices*; the API is `/api/v1/backups*`.

```
backend/data/openinspect.db                  live database (WAL)
backend/data/openinspect.db-wal / -shm       WAL sidecars
backend/data/openinspect.pre-restore-<ts>.db.bak   safety copy created by a restore
backend/data/backups/openinspect-<utc-ts>.db       verified snapshots
```

* **Backup** uses SQLite's online `VACUUM INTO`, which yields a consistent snapshot while the service
  keeps writing. The target name carries a UTC timestamp with microseconds; if that name already exists
  the manager retries with a fresh timestamp and finally refuses (`backup_exists`). A backup therefore
  can never overwrite an existing file.
* **Restore** requires `confirm: true`. It then, in this order: validates the candidate (SQLite magic,
  `PRAGMA integrity_check`, required tables, schema version), copies the live database to
  `<db>.pre-restore-<ts>.bak`, removes the stale WAL sidecars, and atomically replaces the database.
  Any failed validation aborts before touching anything. **A service restart is required afterwards** —
  the running process keeps its own open connection.
* Restoring a *newer* schema version over the code is not supported; migrations only move forward.

## 9. Reporting & export

* `GET /reports/summary` — task/event/run aggregates for a window (default 7 days).
* `GET /reports/runs/{id}` — one run: task, statistics, event list, provenance statement.
* `GET /reports/runs/{id}/export?format=csv|json` — file download; the CSV has a flat
  `section,field,value` block plus one row per event. Tests assert the export matches the database
  record field-by-field.
* `GET /reports/summary/export?format=csv|json` — summary export.

There is no PDF/HTML generator in 0.1.x (out of scope for Phase 3).
