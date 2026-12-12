# Phase 4 — Read-Only Audit (Phase 1–3), performed before any Phase 4 edit

> OIV-004 §一: "先只读审计 Phase 1–3，确认真实实现和遗留风险". No file was modified by this audit.

## 1. Environment at audit time

| Item | Value |
|---|---|
| Working tree | `E:\AI-Robot\OpenInspectVision` (only location in scope) |
| Edge service | **stopped** (the previous session's wrapper job was cancelled; no uvicorn listening) |
| Backend tests (Phase 3 exit) | 82 passing |
| E2E suites (Phase 3 exit) | console 11 · screenshots 7 · vision 4 · business 4 · offline 1 |
| Database | `backend/data/openinspect.db` — SQLite, WAL, schema v1 (created lazily on first start) |
| Model | `backend/models/ssd_mobilenet_v1.onnx` (29,461,455 B, sha256 `b8fba5e4…1058`) |

## 2. Real implementation inventory

| Area | Module(s) | Note |
|---|---|---|
| App factory | `openinspect/app.py` | eager DB init + `/db/*`, vision router, business router, WS, SPA hosting, system endpoints |
| Config | `openinspect/config.py` | pydantic-settings, `OIV_*` env prefix, `.env` support |
| Entry point | `openinspect/__main__.py` | argparse → `uvicorn.run("openinspect.app:app")`, log level fixed to `info` |
| Vision engine | `openinspect/vision/*` | loader/provider/engine/detectors/sources/pipeline/h264 — unchanged since Phase 2 |
| Vision runtime | `openinspect/vision_runtime.py` | engine + sources + pipeline + hub + Phase 3 listener hooks |
| Persistence | `openinspect/db/**` | database, migrations v1, repositories, services, seed |
| Business API | `openinspect/routers/business.py` | tasks/events/runs/reports/db |
| Legacy start | `scripts/start.ps1`, `scripts/start.cmd` | build-if-stale + `python -m openinspect` |

## 3. Phase 3 residual issues confirmed in code (OIV-004 §二)

### P3-R01 — repeated Stop is not fully idempotent
`routers/business.py::stop_task` has two closing paths:
1. engine session live → `listener.finish(stats=engine.finish_stats())` then `engine.stop(...)`;
2. no live session → `listener.finish(stats={}, ...)` **or** `runs.finish_run(..., stats={})` for open runs.

`RunService.finish_run` guards a **closed** run (`if run.status in terminal: return run`), and
`VisionRuntime.stop()` returns early when `_pipeline is None` (Phase 3 fix). What is *missing*:
- concurrent `POST /stop` from two threads can interleave `finish()` + the open-run fallback;
- the response body is not a stable description of what happened (no `alreadyFinished` flag);
- a stop after a restart (run `interrupted`) still walks the "open runs" fallback (harmless but undocumented);
- no test exercises repeated/concurrent stop.

### P3-R02 — no source pre-validation on start
`routers/business.py::start_task` calls `engine.start(source_id, ...)` directly. `SourceStore.get()`
uses an **in-memory index** (`sources.py`), so a file deleted on disk after import is only detected
when OpenCV fails to open it, deep inside the pipeline. Permissions/format problems surface as a late
`capture_error` WS message instead of a structured 4xx before the task leaves `scheduled`.

### P3-R03 — model registry not persisted / not re-validated
- `model_records` table exists (migration v1) but **no row is ever written**; the real registry is
  `vision/catalog.py` (code constant) + `InferenceEngine.list_models()` (live directory check).
- There is no SHA-256 re-verification at load time beyond `expected_sha256` in `ModelLoader.inspect()`
  (need to confirm it is always applied), no "license unknown" state, and no persisted
  "last loaded" record. A restart simply auto-loads whatever is in `backend/models/`.

## 4. Runtime reliability gaps (OIV-004 §三)

| Requirement | Current state | Gap |
|---|---|---|
| Startup health checks (DB, model dir, input dir, engine) | DB failure is caught and logged; model autoload failures logged | no aggregated health report, no input-dir check, no structured readiness endpoint |
| Graceful shutdown | `lifespan` finally → `vision.shutdown()` + `business_runtime.close()` | source upload dir not cleaned, WS clients not notified, no shutdown ordering log |
| Restart → `interrupted` | implemented and evidence-tested (Phase 3) | — |
| Unified API errors | `BusinessError`/`DatabaseError` handlers + FastAPI default 422 | vision router uses its own `{"detail":{code,message}}`; no global catch-all → unhandled errors return FastAPI HTML/plain 500 |
| Structured logs | `logging.basicConfig`-free; uvicorn default format | no timestamp/module/task/run/error-code fields, no file logging |
| Log rotation / disk protection | none | — |
| Central config, defaults, precedence | `config.py` has defaults + env; no CLI/env precedence documentation, no validation of paths | — |
| DB backup / restore | none | — |

## 5. Licensing state (OIV-004 §四)

`THIRD_PARTY_LICENSES.md` (Phase 2 revision) lists Python/npm packages and flags the OpenCV wheel's
bundled FFmpeg and `av`'s libx264 as **needing re-verification** (R-09). `MODEL_LICENSES.md` covers the
bundled SSD MobileNetV1 (Apache-2.0) and the rejected YOLO/Kalray candidates. Neither has yet
distinguished runtime/dev/optional dependencies, nor enumerated the wheel-internal native libraries.

## 6. Install/start experience (OIV-004 §五)

`start.ps1` builds if stale and starts uvicorn, but: no dependency check, no port-in-use handling, no
data/model directory separation guidance, no first-run initialisation message, no failure diagnostics,
and the version string is a literal in `config.py`.

## 7. Things Phase 4 must **not** change

* Vision engine behaviour (loader/engine/detectors/pipeline) — only additive hooks.
* SQLite schema v1 semantics — additive migration only (v2).
* UI design system and page structure — additive panels/banners only.
* No Git operations, no system configuration, no service/task/registry/autostart entries.
