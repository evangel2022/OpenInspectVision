# OIV-004 · Phase 4 Exit & Acceptance Report — Edge Runtime & Release Hardening

| | |
|---|---|
| Project | OpenInspect Vision 0.1.0 — Edge-First Robotics Vision Platform |
| Phase | Phase 4 — Edge Runtime & Release Hardening (OIV-004) |
| Working directory | `E:\AI-Robot\OpenInspectVision` (only location modified) |
| Engine | DeepSeek Harness |
| Date | 2026-12-12 (Asia/Shanghai) |
| Verdict | **PASS_WITH_RESERVATIONS** — all P0 items pass with automated evidence. The product is deployable, restart-safe, licence-audited and performance-regression-clean from a *source* distribution. Two categories of residual risk are recorded in §11 and none of them blocks an 0.1.x source release; they block only a *binary bundling* release. |

---

## 1. Read-only audit first (OIV-004 §一)

`docs/reports/PHASE4_AUDIT.md` records the audit performed before any edit: real module inventory,
the confirmed Phase 3 residuals (P3-R01/02/03) located in code, the runtime-reliability gaps, the
licensing state, and the install/start gaps. It also lists what Phase 4 must **not** touch
(vision engine behaviour, schema v1 semantics, UI design system, no Git/system changes).

---

## 2. P0-1 — Repeated Stop idempotency (P3-R01)

**Implementation** (`openinspect/task_locks.py`, `routers/business.py::stop_task`)

* Per-task re-entrant lock with reference counting (`TaskActionLocks`) serialises the *whole* stop
  sequence (read state → finalise run → stop engine → finish task) across request threads.
* `RunService.finish_run` treats a terminal run as final: a late or duplicate finalisation returns the
  stored record instead of recomputing it, so `processed_frames`, `average_fps`, `p95_*` are never
  zeroed.
* The response is now explicit and stable:
  `{task, run, alreadyFinished, outcome: "stopped" | "finalised" | "no-op", reason}`.
* Repeated release is impossible: `VisionRuntime.stop()` returns early when no pipeline is live, and
  `run_once()` swallows duplicate finalisation errors.

**Evidence** — `backend/tests/test_phase4_stop.py` (6 tests, real app + real SQLite + real engine):

| Test | What it proves |
|---|---|
| `test_repeated_stop_is_idempotent_and_preserves_measurements` | 3 sequential stops: 2nd/3rd return `alreadyFinished: true`, `outcome: "no-op"`, identical frames/FPS/P95 |
| `test_stop_after_engine_finished_keeps_measured_summary` | Stop pressed after EOF self-completion keeps the measured summary |
| `test_concurrent_stop_requests_never_zero_statistics` | **6 concurrent stops**: exactly one performs the transition, five are no-ops, the single run keeps its measurements and the DB agrees |
| `test_stop_then_cancel_does_not_regress_task_state` | Cancelling a completed task → 409 `invalid_transition`, status unchanged |
| `test_stop_on_scheduled_task_is_a_stable_noop` | Never-started task → stable `cancelled`, second call is a no-op |
| `test_task_locks_are_reference_counted` | No leaked lock entries |

---

## 3. P0-2 — Input source pre-validation (P3-R02)

**Implementation** (`vision/sources.py::preflight`, `routers/business.py::start_task`)

Before the engine starts, the source is checked for: store membership, file existence, regular-file
and non-zero size, process readability, supported extension, and (OpenCV) successful decode of the
first frame. Each failure maps to a structured 422 code:

`source_unknown` · `source_missing` · `source_unreadable` · `unsupported_format` · `decode_failed`

`SourceError` is now handled globally (422 + `{code, message}`), and the successful start response
echoes the verified descriptor (`source: {sourceId, fileName, kind, width, height, sizeBytes}`).
No run/task transition happens on a failed pre-flight. If a file disappears *after* the check, the
pipeline's existing `capture_error` path handles it without crashing the service.

**Evidence** — `backend/tests/test_phase4_sources.py` (7 tests): unknown id, deleted file, truncated
file, corrupted content, unsupported extension (renamed on disk), removal while running (service stays
healthy and the run can still be stopped), and the dimensions reported by the pre-flight.

---

## 4. P0-3 — Model registry persistence + integrity (P3-R03)

**Implementation**

| Piece | File | Content |
|---|---|---|
| Schema v2 | `db/migrations.py` | Additive columns on `model_records`: `source_url`, `status`, `integrity_ok`, `license_ok`, `size_bytes`, `last_verified_at`, `last_loaded_at`, `last_error`, `verification` |
| Registry service | `db/services/model_registry.py` | Verification pipeline + persistence; approved-licence list; six states |
| Runtime | `model_runtime.py` | Verification at startup, usable-model gate for auto-load |
| Repository | `db/repositories/models.py` | Upsert with verification fields, `upsert_loaded`, `set_error` |

Verification (per model, on every start and on demand via `POST /models/registry/verify`):
file exists → regular file, non-zero, under size cap → SHA-256 compared with the reviewed hash →
ONNX decodability (`ModelLoader.inspect`) → licence review (`Apache-2.0`/`MIT`/`BSD` approved;
`user-supplied` **not** approved).

Persisted states: `present` (usable), `missing`, `mismatch`, `invalid`, `unlicensed`, `error`.
A model is only reported usable when `status=present` **and** `integrity_ok` **and** `license_ok`.
Auto-load is gated on that; on restart the model files are re-verified and **load state is never
restored** (`last_loaded_at` is history for reporting only).

Phase 2 capabilities are unchanged: load / unload / hot-swap / CPU inference all still work
(`vision.spec.ts` 4/4 and `console.spec.ts` model tests pass).

**Evidence** — `backend/tests/test_phase4_models.py` (8 tests, real weights + corrupted copies):

| Test | Result |
|---|---|
| real model verified, persisted, usable | `status=present`, `integrity_ok`, `license_ok`, correct SHA-256 |
| one byte flipped (same size) | `status=mismatch`, not usable, error names the hash mismatch |
| truncated file | `status=mismatch/invalid`, not usable |
| missing file | `status=missing`, not usable, listed under `problems` |
| user slot without licence review | `license_ok=false`, not usable |
| verification recorded | timestamps, size, expected/actual hash saved |
| load-state history after "restart" | kept for reporting, usability re-derived from verification only |
| schema v2 columns | present on a fresh DB and survive re-init |

---

## 5. P0 runtime reliability (§三)

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1 | Startup health checks | `health.py::run_startup_checks` — data dir, DB (WAL + `quick_check`), input dir, model dir, engine, log dir, disk space, weight readability; exposed live via `GET /api/v1/system/diagnostics` and the Overview *System health* panel | `test_startup_checks_cover_required_components`, `test_diagnostics_endpoint_reports_operational_state`, `operations.spec.ts` |
| 2 | Ordered shutdown | `lifespan` finally → `vision.shutdown()` (tasks finalised, threads joined, capture released) → `hub.close_all()` (clients notified + closed) → DB connections closed | `test_shutdown_releases_engine_and_websocket`, `test_shutdown_marks_running_session_interrupted`, clean-env step 12 |
| 3 | Restart → `interrupted` | inherited from Phase 3 and re-verified in Phase 4 | `test_restart_marks_active_task_and_run_interrupted` (Phase 3) + clean-env step 10 |
| 4 | Unified API errors | Global handlers for `BusinessError`, `SourceError`, `ModelLoadError`, `DatabaseError` and a catch-all `Exception` → `{"detail":{"code","message"}}` | `test_error_responses_have_stable_shape` |
| 5 | Structured logs | `logsetup.py` — `ts LEVEL module message key=value` with `task_id`, `run_id`, `error_code` | `test_log_records_carry_task_and_error_context`, `test_structured_log_file_is_written` |
| 6 | Rotation + disk protection | 5 MiB × 5 `RotatingFileHandler`; file logging disabled with a warning below 512 MiB free | `test_log_rotation_configuration` |
| 7 | Central configuration | `config.py` (pydantic-settings, `OIV_*`, `.env`), documented defaults and precedence | README §Configuration |
| 8 | Backup/restore | `backup.py::BackupManager` — `VACUUM INTO` snapshots, collision-safe names, integrity validation, safety copy, confirmation | `test_phase4_backup.py` (10 tests) |

**Backup/restore safety evidence** (`backend/tests/test_phase4_backup.py`):

* backup creates a verified snapshot containing the records
* a backup **never** overwrites an existing file (frozen clock → refuses with `backup_exists`); three
  backups in the same second get three distinct files
* restore requires confirmation (`restore_not_confirmed`, live DB untouched)
* restore round-trip preserves records and keeps a **safety copy** of the pre-restore database
* corrupt file → `backup_not_sqlite` before anything is touched
* foreign SQLite file without the product tables → `backup_wrong_schema`
* missing database → `backup_no_database`; listing marks damaged files as `invalid`
* over HTTP: `confirm:false` → 409 `restore_not_confirmed`

---

## 6. P0 — Third-party licence & model distribution audit (§四)

Full report: **`THIRD_PARTY_LICENSES.md`** (rewritten) and **`MODEL_LICENSES.md`** (updated).

### Findings (evidence-based)

| Area | Result |
|---|---|
| Python dependencies | 49 installed distributions (19 direct + 30 transitive): MIT 20, BSD-2/3 17, Apache-2.0 5, ISC 1, PSF-2.0 1, MPL-2.0 1 (`certifi`). **No GPL/AGPL package.** |
| Frontend production | 52 packages (MIT 34, ISC 12, BSD-3 2, Apache-2.0 1, OFL-1.1 2). Dev 173 / e2e 3 — not distributed. |
| OpenCV wheel | `cv2/LICENSE.txt` is **MIT** (the opencv-python bindings); the OpenCV library is **Apache-2.0**; the bundled `opencv_videoio_ffmpeg4120_64.dll` is an **LGPL** FFmpeg build (`--enable-libopenh264 --enable-libvpx --enable-libaom`, no `--enable-gpl`, `libavcodec license: LGPL v2.1 or later`). `LICENSE-3RD-PARTY.txt` carries the LGPL text. |
| PyAV wheel | Bindings BSD-3-Clause, but the vendored FFmpeg is built `--enable-version3 --enable-libx264 --enable-libx265` → **GPL-2.0-or-later** (libx264/libx265 are GPL). The wheel ships **no** FFmpeg/x264 licence text. |
| ONNX Runtime | MIT; `ThirdPartyNotices.txt` covers 70 components, none GPL. |
| NumPy | BSD-3-Clause (with BSD-3-attribution OpenBLAS/LAPACK attribution requirement). |
| Model weights | SSD MobileNetV1 COCO, **Apache-2.0**, hash-pinned; fetched at install time, not committed. |
| Model code | No TensorFlow Object Detection API source is shipped — decoding/anchor/NMS is this project's own code. |
| Rejected | YOLO/Ultralytics (AGPL-3.0), Kalray raw export (technically incompatible). |

### The significant fix this phase

The audit found that `vision/h264.py` instantiated a **libx264 (GPL) encoder context at import time**,
so the GPL library was loaded into the process on every start even with the default
`OIV_STREAM_CODEC=jpeg`. **Fixed in Phase 4:**

* `h264.py` no longer imports `av` at module level; `probe_h264()` is lazy and returns `False` unless
  `OIV_ALLOW_GPL_CODECS=1`;
* `VisionRuntime.stream_prefer_h264` therefore defaults to `False`;
* `backend/tests/test_phase4_licensing.py` asserts that importing the module and constructing a
  `FrameEncoder` leave `sys.modules['av']` unset, and that the runtime does not prefer H.264 without
  the acknowledgement.

**Result:** in the default configuration the process executes **no GPL code at all**.

### Unresolved (recorded, not claimed compliant)

| ID | Item |
|---|---|
| U-02 | The PyAV wheel ships no GPL licence texts — if a binary bundle ever includes it, the texts must be added by the bundler |
| U-04 | The 6 demo stills (`assets/vision/samples/*.jpg`) carry source metadata but no per-image licence/author proof; they are demo/test inputs, excluded from the product runtime |
| U-08 | `.npmrc` points at a mirror (build-time only) |
| U-10 | GPU path (`onnxruntime-gpu` + CUDA/cuDNN) is uninstalled and unaudited; its licences are not open-source |
| — | COCO training-data image-level licences cannot be established; recorded under `MODEL_LICENSES.md` |

---

## 7. P0 — Install & start experience (§五)

`scripts/start.ps1` (rewritten) + `openinspect/preflight.py`:

* single entry point (`start.ps1`, `start.cmd`, or `python -m openinspect`);
* pre-flight: Python ≥ 3.12, required packages (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`,
  `numpy`, `cv2`, `onnxruntime`, `psutil`), optional packages (`av`, `PIL`) as warnings, data-dir
  writability, model weights, **port availability**;
* **a busy port is reported, never resolved by killing a process** (verified: with a listener on
  :8000 the pre-flight exits 1 and names the URL; the other process was untouched);
* separate directories: code `backend/openinspect`, data `backend/data`, models `backend/models`;
* first start announces database creation; missing weights produce a warning plus the fetch command;
* success prints the local URL, API docs URL, data/model/log directories;
* failure writes `artifacts/startup/start-<timestamp>.log` with the full diagnosis (`-Check` runs the
  pre-flight only);
* no service, scheduled task, registry entry or autostart item is created.

---

## 8. P0 — Clean-environment verification (§六)

`scripts/verify_clean_env.ps1` + `scripts/clean_env_check.py` build an **isolated** environment
(own venv, own data dir, own database, port 8100) and run the full sequence. Result: **all steps pass**.

| Step | Result |
|---|---|
| 1 isolated venv from `requirements.txt` | Python 3.12.13 |
| 2 fresh data dir + new database | `artifacts/clean-env/data` (development DB untouched) |
| 3 model weights | `ssd_mobilenet_v1.onnx` 28.1 MB |
| 4 service start | ready in 1 s |
| 5 real ONNX model on CPU | `ssd-mobilenet-v1-coco` loaded in 1277 ms, registry verified |
| 6 image import + CPU inference | 640×426 imported, measured inference avg **21–22 ms** |
| 7 video import + continuous inference | 450-frame clip, 41+ frames processed |
| 8 WebSocket stream | 10 frame messages received |
| 9 task + persisted events | `INS-0001` completed, **3** events with `provenance=model_inference` |
| 10 restart persistence | task, run summary (`51 frames, p95 23.9 ms`) and 3 events survived; no phantom session |
| 11 CSV / JSON export | CSV 1157 B (3 event rows), JSON 6014 B identical to the DB record |
| 12 stop + resource release | process exited, port 8100 released, isolated DB intact (124 KB) |

Machine-readable evidence: `artifacts/clean-env/results.json`, `artifacts/phase4/clean-env-report.json`.

---

## 9. Performance regression (§八)

`python scripts/benchmark.py --label phase4-30min --seconds 1800 --loop`, persistence **enabled**.
Raw data: `artifacts/perf/phase4-30min-20261212-070915.json`.

| Recorded fact | Value |
|---|---|
| Machine | Intel Core i5-14600KF, 14 cores / 20 threads, 32,557 MB RAM |
| GPU | NVIDIA RTX 5050, driver 621.14 (**not used** — CPU inference) |
| Model | `ssd-mobilenet-v1-coco` (SSD MobileNetV1 COCO, Apache-2.0), input 300×300 |
| ONNX Runtime | 1.32.0, `CPUExecutionProvider` only, 4 intra-op threads |
| Video | 1280×720, 25 fps, 450 frames (looped), processed frames 640×426 |
| Duration | 1800.1 s (30 min), 1,696 samples |

| Target | Result | Verdict |
|---|---|---|
| ≥ 15 FPS single stream | **20.00 fps effective**, avg 20.05, min 19.16 | ✅ |
| E2E P95 ≤ 100 ms | **29.52 ms** (avg 20.78 ms) | ✅ |
| Bounded queue | max depth **1** / capacity 3, 0 frames dropped | ✅ |
| 30 min continuous | completed, session `running` in every sample | ✅ |
| No sustained memory growth | RSS 271.9 → 272.5 MB across six 5-minute blocks (max 277.8) | ✅ |
| Warm inference | avg 19.86 ms, P95 28.51 ms | ✅ |

Per-block stability (5-min windows): 20.04/20.06/20.07/20.09/20.02/20.03 fps, E2E P95 max
30.2/30.3/30.3/30.0/28.8/31.4 ms — flat over the whole run.

> These are measurements on **one reference machine** with the recorded configuration; they are not a
> guarantee for other hardware.

---

## 10. Test results (final)

| Suite | Command | Result |
|---|---|---|
| Backend (unit + persistence + Phase 4) | `pytest backend/tests` | **127 passed** (82 before Phase 4, +45) |
| Frontend unit | `vitest run` | 4 passed |
| Frontend typecheck / build | `tsc -b`, `vite build` | clean / built |
| Console E2E | `console.spec.ts` | 11 passed |
| Vision E2E (Phase 2 regression) | `vision.spec.ts` | 4 passed |
| Business E2E (Phase 3 regression) | `business.spec.ts` | 4 passed |
| Operations E2E (Phase 4) | `operations.spec.ts` | **6 passed** |
| Screenshots | `screenshots.spec.ts` | 7 passed |
| **Total E2E** | | **32 passed** (25 + 7 screenshots) |
| Offline contract | `verify_offline.ps1` | passed |
| Clean environment | `verify_clean_env.ps1` | **passed (12 steps)** |
| 30-minute performance | `benchmark.py --seconds 1800` | **passed** |

Phase 4 backend test files: `test_phase4_stop.py` (6), `test_phase4_sources.py` (7),
`test_phase4_models.py` (8), `test_phase4_backup.py` (10), `test_phase4_runtime.py` (9),
`test_phase4_licensing.py` (5).

---

## 11. Risks and residual gaps (non-blocking for a source release)

| ID | Risk | Impact | Mitigation |
|---|---|---|---|
| **R-01** | **Binary bundling is not covered.** Publishing a packaged binary that includes PyAV would trigger GPL obligations (and the wheel lacks the licence texts). | Blocks a binary release only, not a source release. | Documented in `THIRD_PARTY_LICENSES.md` §6; if a bundle is ever produced, drop/relax `av` or ship the GPL texts + source offer. |
| **R-02** | Demo stills / COCO training data image-level licences cannot be proven (U-04). | Demo materials only; excluded from the runtime. | Replace with project-owned footage before any promotional release if needed. |
| **R-03** | GPU (CUDA) path unaudited and unavailable: ORT build has no CUDA provider. | No GPU acceleration; CPU path meets the targets. | Reported honestly in the API/UI; documented as a Phase 5+ option. |
| **R-04** | Startup health checks run *before* model auto-load, so the engine check is `warn` for the first moments. | Cosmetic only. | `/system/diagnostics` re-evaluates the engine live, so the panel turns green once loaded. |
| **R-05** | `jinja2` / `reportlab` are declared but never imported; `requirements.txt` mixes runtime and test dependencies. | Slight bloat in the install. | Recorded as U-05/U-06; cleaning them changes the pinned environment, deferred to avoid destabilising a passing release. |
| **R-06** | Restore requires a manual service restart (the running process holds its connection). | Operational step. | The API returns `restartRequired: true` and the UI explains it. |
| **R-07** | The Overview system snapshot polls only until the model reports as loaded, then stops. A model that is unloaded manually later is not re-polled. | Cosmetic on that page only (Models page always shows live state). | Refresh the page or use Models & Devices. |
| **R-08** | Single-operator, no authentication. | Out of 0.1.x scope (loopback-only). | Documented; the service binds `127.0.0.1`. |

No data corruption, no unrecoverable state, no licence AGPL/GPL exposure in the default runtime, and
no regression of the core vision functionality was found.

---

## 12. Deliverables

| Deliverable | Location |
|---|---|
| Hardened runtime + model management | `backend/openinspect/{task_locks,health,logsetup,backup,model_runtime,preflight}.py`, `routers/business.py`, `vision/sources.py`, `vision/h264.py` |
| Database backup / restore tool | `backend/openinspect/backup.py` + `/api/v1/backups*` + Models page panel |
| Deployment / start scripts | `scripts/start.ps1`, `scripts/start.cmd`, `backend/openinspect/preflight.py` |
| Licence audit report | `THIRD_PARTY_LICENSES.md`, `MODEL_LICENSES.md` |
| Clean-environment report | this report §8 + `artifacts/clean-env/*`, `artifacts/phase4/clean-env-report.json` |
| Performance regression | this report §9 + `artifacts/perf/phase4-30min-20261212-070915.json` |
| EN/ZH README | `README.md`, `README.zh-CN.md` |
| Screenshots | `docs/screenshots/19-overview-health.png`, `20-models-integrity.png` (+ Phase 1–3 set) |
| Design docs | `docs/PERSISTENCE.md` (§2.2 v2, §8 backup), `docs/API.md` (operations) |
| Phase 4 audit | `docs/reports/PHASE4_AUDIT.md` |

---

## 13. Verdict

**PASS_WITH_RESERVATIONS.**

All P0 acceptance items pass with reproducible evidence: Phase 3 residuals fixed and tested
(6 + 7 + 8 tests), backup/restore safe by construction (10 tests), restart and abnormal-exit handled
(clean-env step 10 + shutdown tests), input errors structured (7 tests), model integrity and licences
audited with the GPL exposure removed from the default runtime (5 tests + evidence in
`THIRD_PARTY_LICENSES.md`), clean-environment deployment verified end-to-end (12 steps), the full
Phase 1–3 regression passes (127 backend + 32 E2E), and the 30-minute performance run meets every
target with flat memory.

The reservations (R-01 binary bundling, R-02 demo asset provenance, R-03 GPU path, R-05 unused
dependencies) are explicitly documented, do not affect the source-distribution release candidate, and
none of them falls under the FAIL criteria (no data corruption, no unrecoverable state, no major
licence uncertainty in the default runtime, no core vision regression).

**Stopping here as instructed — no Git operations performed, no release published, no Phase 5 work
started.**
