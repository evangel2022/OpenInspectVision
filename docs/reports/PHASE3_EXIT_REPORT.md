# OIV-003 · Phase 3 Exit & Acceptance Report — Persistent Data & Inspection Workflow

| | |
|---|---|
| Project | OpenInspect Vision 0.1.0 — Edge-First Robotics Vision Platform |
| Phase | Phase 3 — Persistent Data & Inspection Workflow (OIV-003) |
| Working directory | `E:\AI-Robot\OpenInspectVision` (only location modified) |
| Engine | DeepSeek Harness |
| Date | 2026-12-12 (Asia/Shanghai) |
| Verdict | **PASS** — all P0 acceptance items pass. The SQLite persistence layer, the inspection workflow (tasks → runs → events → disposition → reports) and CSV/JSON export are implemented, exercised through the real HTTP API and the real UI, and proven to survive a service restart. Four non-blocking observations are recorded in §9; none of them breaks a P0 requirement. |

---

## 1. Read-only audit performed first (OIV-003 §一.2)

`docs/reports/PHASE3_AUDIT.md` records the audit: running services (Phase 2 engine loaded, 40 tests
green), the backend module map, **the in-memory business data flow** (`demo-business.ts` singleton used
by 4 pages), the Phase 2 engine integration points (`VisionRuntime.start/pause/resume/stop`,
`_on_publish`, `_on_error`, pipeline stats) and the constraints. No functionality was rebuilt: the
vision engine from Phase 2 is unchanged in behaviour, and Phase 1 UI shell/routes were reused.

---

## 2. What was implemented

### P0-1 SQLite infrastructure — `backend/openinspect/db/`

| Component | File | Content |
|---|---|---|
| Connection/transactions | `database.py` | WAL, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout`, per-thread connections tracked for clean shutdown, `transaction()` (BEGIN IMMEDIATE → COMMIT/ROLLBACK), typed errors (`DatabaseError`, `DatabaseLockedError`, `MigrationError`), atomic `next_sequence()` code allocation |
| Versioned migrations | `migrations.py` | append-only list, transactional, recorded in `PRAGMA user_version`; idempotent; rollback on failure |
| Repositories | `repositories/{tasks,runs,events,models}.py` | parameterised SQL only, row↔dataclass mapping, filters, pagination, compare-and-set transitions, aggregates |
| Services | `services/{tasks,events,runs,detection_events,service}.py` | business rules, state machine, dedupe, disposition audit, run finalisation |
| Seed (opt-in) | `seed.py` | demo records with `provenance=simulation`, never on a non-empty DB |

Database file: `backend/data/openinspect.db` (`OIV_DATABASE_PATH` / `OIV_DATA_DIR` override). Nothing is
written outside the project data directory.

### P0-2 Persisted entities

`inspection_tasks`, `inspection_runs`, `inspection_events`, `model_records`, `event_evidence` — full
column list in `docs/PERSISTENCE.md` §2. Every entity carries its business relation
(`task_id`/`run_id`/`source_id`/`model_id`) and a constrained provenance column.

### P0-3 Inspection task persistence

* create / list (filters + pagination + search) / detail / update / delete
* start / pause / resume / stop / cancel with an enforced state machine
* `created_at`, `started_at`, `completed_at`, `current_run_id` persisted
* duplicate prevention: identical **active** task name rejected; unique `INS-####` codes allocated
  atomically
* **restart recovery**: `running`/`paused` → `interrupted` (never silently resumed)

### P0-4 Detection event persistence

* `BusinessListener` sits between the engine and the store: it receives every processed frame,
  applies the detection policy (confidence ≥0.60, severity bands, 30 s per-label debounce, max 2 per
  frame, unique dedupe key per run+label) and persists only business-relevant events with
  `provenance=model_inference`
* manual findings (`provenance=manual`) and seeded demo data (`provenance=simulation`) are separate paths
* query by time / severity / category / task / run / status / provenance / free text, paginated
* acknowledge → resolve / false-positive (note + operator + timestamp stored) and reopen

### P0-5 Run summaries

Background: **a frame is never written as an event**; a run is written once (with periodic cheap
progress checkpoints) and finalised with the pipeline's measured statistics:

```
processed_frames, dropped_frames, failed_frames, average_fps,
p50_latency_ms, p95_latency_ms, p95_e2e_ms, model_load_ms,
events_total, events_open, events_by_severity, result_summary{measured,unavailable}, error_summary
```

Unmeasured values are `NULL` (and listed in `result_summary.unavailable`); a late `stop` never
overwrites a measured summary.

### P0-6 API (all under `/api/v1`, envelope `{data, transport, generatedAt}`)

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/tasks` | list (status/source/search/pagination) · create |
| GET/PATCH/DELETE | `/tasks/{id}` | detail (+latest run, event count) · update · delete |
| POST | `/tasks/{id}/start` | start the real engine for this task → creates the run |
| POST | `/tasks/{id}/pause` · `/resume` · `/stop` · `/cancel` | state transitions |
| GET/POST | `/events` | filtered, paginated register · log manual finding |
| GET | `/events/{id}` | detail incl. evidence |
| POST | `/events/{id}/acknowledge` · `/resolve` · `/false-positive` · `/reopen` | disposition |
| GET | `/runs` · `/runs/{id}` | run list · run detail with events |
| GET | `/reports/summary` | aggregates (window days) |
| GET | `/reports/overview` | Overview page aggregates |
| GET | `/reports/runs/{id}` | single-run report |
| GET | `/reports/runs/{id}/export?format=csv\|json` | run export (download) |
| GET | `/reports/summary/export?format=csv\|json` | summary export |
| GET | `/db/health` | schema version, journal mode, tables, counts, quick_check |

Errors: `{"detail":{"code","message"}}` with 404 `task_not_found`/`run_not_found`/`event_not_found`,
409 `invalid_transition`/`engine_busy`/`task_frozen`/`duplicate_task`/`task_active`,
422 `source_required`/`note_required`/`invalid_*`, 503 `database_unavailable`/`database_locked`.

### P0-7 Frontend (all six pages)

| Page | Phase 3 change |
|---|---|
| Overview | task/event/run KPIs and status distribution now come from the persisted store (`/reports/overview`); the camera tiles stay simulation-labelled |
| Inspection | rewritten: task creation dialog, server-side filters/search, task detail, start/pause/resume/stop/cancel/delete, run history with measured values, interrupted-task explanation |
| Events | rewritten: persistent register with status/severity/provenance filters, pagination, search, detail panel, acknowledge, resolve (note required), false-positive, reopen, manual finding dialog |
| Reports | rewritten: summary metrics, run list, single-run report (statistics, task, source, model, event table, measured/unavailable banner), CSV + JSON export |
| Models & Devices | **unchanged** (Phase 2 real engine management still works — regression-tested) |
| Live Vision | **unchanged** (Phase 2 real inference + WebSocket still works — regression-tested) |

`lib/demo-business.ts` is no longer used by any page; business pages have **no fixture fallback**
(loading / empty / error states are explicit).

### P1 Report export

CSV and JSON run + summary export with `Content-Disposition` download; failures surface as a toast with
the API error code. Tests assert the exported values equal the database record (frames, P95, event
count, per-event provenance).

---

## 3. Schema & migration versions

* Schema version: **1** (`PRAGMA user_version = 1`), journal mode **WAL**, foreign keys **ON**.
* Migration v1 creates the five tables and their indexes (see `docs/PERSISTENCE.md` §2).
* Re-running the application on an existing database applies nothing and preserves all rows
  (`test_migrations_are_idempotent_and_preserve_data`); a broken migration rolls back completely
  (`test_failed_migration_rolls_back_and_leaves_version_unchanged`).

---

## 4. Automated test results

| Suite | Command | Result |
|---|---|---|
| Backend unit + persistence + API integration | `pytest backend/tests` | **82 passed** (was 40 after Phase 2; +42 new) |
| Frontend unit | `vitest run` | 4 passed |
| Frontend typecheck | `tsc -b` | 0 errors |
| Production build | `vite build` | success (440.97 kB / 130.74 kB gzip) |
| Console + screenshots E2E | `playwright test console.spec.ts screenshots.spec.ts` | **18 passed** |
| Vision E2E (Phase 2 regression) | `playwright test vision.spec.ts` | **4 passed** |
| Business E2E (Phase 3) | `playwright test business.spec.ts` | **4 passed** |
| Offline contract | `scripts/verify_offline.ps1` | **1 passed** |
| Restart evidence | `scripts/restart_evidence.py before/after` | **16/16 checks** |
| Inference→event evidence | `scripts/inference_evidence.py` | **12/12 checks** |
| Phase 3 performance | `scripts/phase3_perf.py` | see §6 |

Phase 3 backend tests (real SQLite files per test — **no mocked repositories**):

* `test_db_platform.py` (9): initialisation/WAL/table set, constraint enforcement, migration idempotency
  + data preservation, failed-migration rollback, restart persistence, restart marks tasks/runs
  interrupted, unavailable-path error, SQL-injection resistance (parameterised queries), concurrent
  writers serialise without corruption.
* `test_business_workflow.py` (28): task codes/validation/duplicate-name/state machine/update
  rules/filters/pagination, single open run, inference events + dedupe, disposition transitions with
  audit, false positives, event filters, provenance preservation, detection policy (threshold, severity
  bands, debounce, per-frame cap), run summaries (measured vs null), run event counters, report
  aggregates, not-found handling.
* `test_business_api.py` (15): CRUD round-trips over HTTP, validation/error codes, task actions require an
  engine, start without source rejected, manual event + full disposition, filters/pagination,
  **real inference → persisted events → completed run**, video run + CSV/JSON export equality,
  late-stop idempotency (keeps measurements), and restart not faking a running task.

Acceptance matrix (OIV-003 §六):

| # | Requirement | Evidence | Status |
|---|---|---|---|
| 1 | Database initialisation succeeds | `test_database_initialises_with_schema_and_wal`, `/db/health` | ✔ |
| 2 | Migration succeeds; repeated start does not damage data | `test_migrations_are_idempotent…`, `test_failed_migration_rolls_back…` | ✔ |
| 3 | Task created → app restart → still present | `test_data_survives_application_restart`, restart evidence `taskPersisted` | ✔ |
| 4 | Real inference events persisted and queryable | `test_real_inference_persists_events_and_run`, inference evidence 12/12 | ✔ |
| 5 | Acknowledge / resolve / false-positive persisted | `test_event_disposition_transitions_and_audit`, `test_false_positive_disposition_is_distinct` | ✔ |
| 6 | Run summary queryable after the run | `test_run_summary_records_only_measured_values`, restart evidence `runFramesPreserved` | ✔ |
| 7 | Pagination, filters, joins correct | `test_event_filters_and_pagination_over_http`, `test_task_list_filters_and_pagination` | ✔ |
| 8 | Database errors handled clearly | typed handlers → 503, `test_database_unavailable_path_reports_typed_error` | ✔ |
| 9 | Restart never revives a stopped task as running | `test_restart_marks_active_task_and_run_interrupted`, restart evidence `activeTaskNowInterrupted` + `engineSessionIdle` | ✔ |
| 10 | Live Vision functionality intact | `vision.spec.ts` 4/4, `console.spec.ts` live-vision check | ✔ |
| 11 | Phase 1 six-page regression | `console.spec.ts` 11/11 + screenshots | ✔ |
| 12 | Phase 2 image/video/CPU ONNX/WebSocket regression | `vision.spec.ts` 4/4 (real image detections, video stream, pause/resume/stop, benchmark) | ✔ |
| 13 | CSV/JSON export matches DB records | `test_video_run_summary_and_export_roundtrip`, inference evidence `reportMatchesDb`/`csvMentionsEvents` | ✔ |
| 14 | Provenance consistent along the chain | `test_event_provenance_is_preserved_per_source`, UI provenance filters and badges, `PROVENANCE_LABEL` | ✔ |

---

## 5. Restart persistence & inference evidence (real runs)

**Restart** — `artifacts/phase3/restart-evidence-20261212-003619.json` (16/16 checks true):

```
task persisted & completed          ✔      run persisted, status completed       ✔
run frames preserved (64)           ✔      run p95 preserved (38.266 ms)         ✔
event resolved + note + operator    ✔      counts unchanged                      ✔
active task: running → interrupted  ✔      no task falsely running               ✔
engine session idle                 ✔      schema version + WAL unchanged        ✔
```

**Real inference → events** — `artifacts/phase3/inference-evidence-20261212-003659.json` (12/12):

```
run run-…: 20 frames · 19.42 FPS · p95 38.02 ms · provenance model_inference
events: EVT-00219 minor 0.784 · EVT-00220 info 0.6453 · EVT-00221 info 0.6559
        all provenance=model_inference, frame ids present, one event per label,
        3 events from 20 frames (never per-frame), report + CSV agree with SQLite
```

---

## 6. Performance impact

Measured with `scripts/phase3_perf.py` (same clip, same engine settings, event persistence ON), compared
with the Phase 2 baseline `artifacts/perf/warm-60s-*.json` on the same machine:

| Metric | Phase 2 (no persistence) | Phase 3 (with SQLite events + runs) | Δ |
|---|---|---|---|
| Effective FPS | 19.06 | **20.22** | +1.2 |
| FPS (1 Hz avg) | 20.84 | 21.58 | +0.7 |
| Inference avg | 28.58 ms | 29.21 ms | +0.6 ms |
| End-to-end avg | 30.16 ms | 30.41 ms | +0.25 ms |
| End-to-end P95 | 42.40 ms | **40.87 ms** | −1.5 ms |
| Dropped frames | 0 | 0 | — |
| Queue max depth | 1 (cap 3) | 1 (cap 3) | — |
| Event write rate | — | 0.15 /s (debounced) | — |
| CPU (system) | 31.8 % | 32.1 % | +0.3 pp |
| Service RSS | ~272 MB | ~276 MB | +4 MB |

Interpretation: writes are short, WAL-mode inserts on the inference worker thread; with the debounce
policy the write rate is ~0.15 events/s, far below anything that could disturb the 20 FPS pipeline.
The differences are within run-to-run noise (background browser load on this host).

---

## 7. Files added / changed

**Added** — `backend/openinspect/db/{__init__,database,migrations,models,seed}.py`,
`backend/openinspect/db/repositories/{__init__,tasks,runs,events,models}.py`,
`backend/openinspect/db/services/{__init__,errors,tasks,events,runs,detection_events,service}.py`,
`backend/openinspect/business_runtime.py`, `backend/openinspect/business_listener.py`,
`backend/openinspect/schemas/business.py`, `backend/openinspect/routers/business.py`,
`backend/tests/{test_db_platform,test_business_workflow,test_business_api}.py`,
`frontend/src/lib/{business-types,business-hooks,business-format}.ts`,
`e2e/business.spec.ts`, `scripts/{verify_offline.ps1,static_spa.py,restart_evidence.py,inference_evidence.py,phase3_perf.py}`,
`docs/PERSISTENCE.md`, `docs/reports/PHASE3_AUDIT.md`, this report.

**Changed** — `backend/openinspect/{config,app}.py` (DB settings, eager init, error handlers, router),
`backend/openinspect/vision_runtime.py` (**listener hooks only** — no inference changes; plus a
still-image loop path used by tests/evidence), `backend/openinspect/vision/pipeline.py` (still-image
replay when loop=True), `backend/openinspect/db/services/runs.py` (`finish_run` guard),
`frontend/src/pages/{overview,inspection,events,reports}.tsx`, `frontend/src/lib/api.ts`,
`e2e/{console,offline}.spec.ts` (assertions updated from Phase 1 simulation behaviour to the persisted
behaviour), `backend/tests/conftest.py`, `docs/API.md`, `README.md`, `README.zh-CN.md`,
`docs/screenshots/README.md`.

---

## 8. Data provenance & persistence design summary

Full design: `docs/PERSISTENCE.md`. Rules enforced in code:

1. Only `provenance=model_inference` events are written by the engine listener; manual and simulation
   records use separate paths and are marked accordingly.
2. Per-frame detections are **not** persisted; a run stores aggregates only.
3. Unmeasured metrics are `NULL` (+ `result_summary.unavailable`), never estimated.
4. Restart turns active tasks/runs into `interrupted` with an explicit reason.
5. Every API response carries the `{data, transport, generatedAt}` envelope; the console shows
   `persisted` badges and never falls back to fixtures on business pages.

---

## 9. Observations / risks (non-blocking)

| ID | Observation | Impact | Plan |
|---|---|---|---|
| P3-R01 | `vision_runtime.stop()` ignores a second stop when no pipeline is live (guard against overwriting measurements). It reports **503-free success** with the stored run. | None functionally; documented behaviour. | Covered by `test_engine_measured_stats_survive_a_session_restart`. |
| P3-R02 | An operator **Start** on a task whose source has no frames (e.g. source deleted) surfaces `engine_start_failed` from the engine layer. | Clear error, task stays `scheduled`. | Could pre-validate the source in Phase 4. |
| P3-R03 | `model_records` is created and migrated but the engine registry is still the code catalogue; no rows are written yet. | Report/API unaffected; schema is ready. | Phase 4: register loaded models with SHA-256 + license on load. |
| P3-R04 | The dev database in `backend/data/` is runtime state and git-ignored; a clean install starts empty (no demo data unless `OIV_SEED_DEMO_DATA=1`). | Expected; E2E suites create their own records. | — |

No blockers for the Phase 3 scope; the CUDA/GPU limitation from Phase 2 is unchanged and remains
non-blocking.

---

## 10. Verdict

**PASS** — all P0 acceptance items (14/14) pass with automated evidence from a real SQLite database,
the real HTTP API, the real ONNX Runtime pipeline and the real UI. Two independent, reproducible
evidence scripts confirm restart persistence (16/16) and real inference → persisted events → export
(12/12). Performance is unchanged within noise.

Stopping here as instructed — **no Phase 4 work started, no Git operations performed**.
