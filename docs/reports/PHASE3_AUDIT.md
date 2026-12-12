# Phase 3 Read-Only Audit (before implementation)

> Performed before any Phase 3 edit, per OIV-003 §一.2. Read-only: no files were modified by this
> audit. The audit covers the Phase 1 / Phase 2 code that Phase 3 must not break.

## 1. Running state at audit time

| Item | Value |
|---|---|
| Edge service | running on `http://127.0.0.1:8000` (pid 9400, uptime 3 474 s) |
| Model | `ssd-mobilenet-v1-coco` loaded, `CPUExecutionProvider`, ORT 1.32.0 |
| Vision session | idle (no active pipeline) |
| Backend tests | 40 passing (`pytest backend/tests`) |
| Frontend build | `frontend/dist/index.html` present |

## 2. Backend surface (unchanged by Phase 3 except additions)

| File | Role | Phase 3 impact |
|---|---|---|
| `openinspect/app.py` | `create_app()`, system endpoints, vision router, WS routes, SPA hosting | add DB lifespan init + business router; keep all existing routes |
| `openinspect/config.py` | pydantic-settings (`OIV_*`) | add `database_url`, `events_min_confidence`, `events_min_interval_sec` |
| `openinspect/hub.py` + `routers/ws.py` | WS hub, `/ws/vision` | untouched |
| `openinspect/routers/vision.py` | vision REST | untouched |
| `openinspect/vision_runtime.py` | engine + sources + pipeline wiring, `start/pause/resume/stop`, `_on_publish`, `_on_error` | **extension point**: attach a business listener for run tracking + event persistence; no logic change to inference |
| `openinspect/vision/*` | engine, pipeline, detectors, sources, h264 | untouched |
| `openinspect/schemas/vision.py` | Pydantic wire models | untouched |

Workspace `GET /api/v1/system/overview` currently returns real system + live vision numbers and
`realtime: null` when no session is active; Phase 3 will add persisted business KPIs.

## 3. Frontend surface

| File | Current data source | Phase 3 action |
|---|---|---|
| `lib/api.ts` | `withFallback()` → fixtures for business domains; `visionApi` for the engine | add `businessApi` (no fixture fallback) for tasks/events/runs/reports |
| `lib/types.ts` | `InspectionTask` (route/robot oriented), `InspectionEvent` (camera/zone oriented) | extend/align with persisted entities |
| `lib/demo-business.ts` | **in-memory mutable store** used by Inspection (19 refs), Events (8), Overview (3), Reports (4) | replace with API-backed hooks; the module becomes fixtures/seed only |
| `lib/fixtures/*` | demo fixtures for all business domains | keep as "demo" provenance only where still used (e.g. synthetic scenes); no business page may keep silent memory state |
| `pages/overview.tsx` | device live + `demoBusiness.stats()` | real task/event/run aggregates from the API |
| `pages/inspection.tsx` | `demoBusiness.tasks` + client tick | persisted tasks, server state machine, run history |
| `pages/events.tsx` | `demoBusiness.events` | persisted events with filters/pagination + acknowledge/resolve/false-positive |
| `pages/reports.tsx` | fixture report list + `demoBusiness.eventsForTask` | persisted runs + CSV/JSON export |
| `pages/models.tsx`, `pages/live-vision.tsx` | real engine (Phase 2) | untouched |

## 4. In-memory business data flow (to be replaced)

```
demoBusiness (module singleton, browser memory)
  tasks: created by createTask(); status changed by startTask/pauseTask/resumeTask; progress by
         the page's 1.5 s tick(); lost on reload.
  events: seeded (6 records) + addEvent(); status changes via setEventStatus(); lost on reload.
  evidence / reports: static fixtures.
Pages read the singleton directly — there is no server round-trip, so the data is neither durable
nor shared between tabs.
```

Phase 3 moves this to SQLite behind a Service layer. The frontend keeps no authoritative state:
every read goes through `/api/v1/...`.

## 5. Vision engine integration (Phase 2) — where Phase 3 hooks in

- `VisionRuntime.start/pause/resume/stop` already serialize state changes under a lock.
- `_on_publish(frame, jpeg)` receives every processed `FrameResult` (detections + metrics) in the
  worker thread; `_on_error` receives pipeline failures.
- The pipeline exposes `stats` (`frames_processed`, `frames_dropped`, `fps` EMA,
  `inference_ms_window`, `e2e_ms_window`, `queue_age_ms_window`, `loops`), which is exactly what an
  `InspectionRun` summary needs.
- Phase 3 will add a **listener** object (`on_run_started`, `on_frame`, `on_run_finished`) so the
  engine itself is not modified; event derivation (debounced per class, confidence threshold) lives
  in a business service.

## 6. Constraints confirmed

- No PostgreSQL/Redis/cloud DB; SQLite file under `backend/data/` only.
- High-frequency frame data must not be persisted — only events and run summaries.
- Provenance must stay explicit: `model_inference` (real engine), `manual` (operator), `simulation`
  (demo/fixture). Phase 3 adds `manual` to the provenance enum.
- No Git operations, no system configuration changes.
