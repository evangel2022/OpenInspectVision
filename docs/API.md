# OpenInspect Vision — API contract (v1)

Base URL when running the product: `http://127.0.0.1:8000`. Every REST endpoint under `/api/v1`
returns a **transport envelope** so the console can always tell where a number came from:

```json
{ "data": { ... }, "transport": "local-api", "generatedAt": "2026-12-11T19:28:38+08:00" }
```

`transport` is `local-api` for this service and `demo-fixture` for the client-side fallback used by
the not-yet-implemented business domains. Interactive docs: <http://127.0.0.1:8000/api/docs>.

## 1. Phase 1 system surface (implemented)

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/system/health` | Liveness + identity (`status`, `hostname`, `version`, `uptimeSec`, `offline`) |
| GET | `/api/v1/system/info` | Product/runtime descriptor incl. Python + platform fingerprint |
| GET | `/api/v1/system/device` | Real hardware inventory: CPU model/cores/threads, RAM, GPU (`name`, `driver`, `vramTotalMb`) |
| GET | `/api/v1/system/resources` | Live CPU% and memory% sample |
| GET | `/api/v1/system/overview` | System slice of the Overview page, now including live vision state |
| GET | `/api/v1/models/backends` | Execution-provider matrix with `available` + human `detail` |
| GET | `/api/v1/capabilities` | Machine-readable statement of what this build implements |
| GET | `/healthz` | Plain liveness probe |
| GET | `/{path}` | Built SPA (`frontend/dist`) with history-API fallback; `/assets/*` static |

## 2. Vision engine (Phase 2, implemented)

All vision endpoints return the same envelope and use structured errors:

```json
{ "detail": { "code": "unsupported_format", "message": "unsupported file type '.txt' ..." } }
```

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/vision/sources` | Multipart upload of an image or video (`file`). Validates extension, size, decodability and dimensions. Returns a `SourceOut` |
| GET | `/api/v1/vision/sources` | List imported sources (newest first) |
| DELETE | `/api/v1/vision/sources/{id}` | Remove a source and its file (409 if a session uses it) |
| GET | `/api/v1/vision/session` | Current session state + live pipeline statistics |
| POST | `/api/v1/vision/session/start` | `{ sourceId, modelId?, backend?, targetFps?, queueCapacity? }` |
| POST | `/api/v1/vision/session/pause` | Freeze the consumer (frames are held, not dropped) |
| POST | `/api/v1/vision/session/resume` | Continue after pause |
| POST | `/api/v1/vision/session/stop` | Stop the session, release capture + threads + queue |
| GET | `/api/v1/vision/metrics` | Engine inference metrics, session stats and WS hub statistics |
| GET | `/api/v1/models` | Model registry: id, license, sha256, presence, state, live latency |
| GET | `/api/v1/models/state` | Active model metadata: ONNX input/output signature, preprocessing, providers, warnings, load time, latency percentiles |
| GET | `/api/v1/models/detectors` | Detectors actually wired into the engine (empty if none loaded) |
| POST | `/api/v1/models/load` | `{ modelId?, backend }` — load (or hot-swap) a model; falls back to CPU with an explicit warning |
| POST | `/api/v1/models/unload` | Unload the active model (409 while a session runs) |
| POST | `/api/v1/models/switch` | `{ modelId, backend }` — stop session (if any), load the new model, report `previousModelId` |
| POST | `/api/v1/models/benchmark` | `{ iterations, backend? }` — cold start + p50/p95/min/max over a real synthetic frame |

### WebSocket `/ws/vision`

Connect to `ws://127.0.0.1:8000/ws/vision` (or `/ws/vision/{sessionId}`; both feed the same hub).
The server pushes JSON text messages; a slow or disconnected client never grows server memory
(each client has a one-slot latest-frame mailbox).

| message | payload |
|---|---|
| `hello` | `{ hub, session }` — sent on connect |
| `snapshot` | `{ session, hub }` — on state changes and every 10 frames |
| `state` | `{ session }` — on start/pause/resume/stop |
| `frame` | the `FrameOut` payload below |
| `error` | `{ code, message }` — engine/session errors surfaced to the UI |
| `pong` | reply to a client `"ping"` |

`FrameOut` (real inference results only):

```json
{
  "type": "frame",
  "frameId": 161, "sourceId": "src-…", "sourceFrameIndex": 161,
  "inferenceStatus": "ok",
  "detections": [{ "classId": 62, "label": "chair", "score": 0.71, "bbox": [0.45, 0.52, 0.56, 0.77] }],
  "inferenceLatencyMs": 11.07, "endToEndLatencyMs": 11.87,
  "metrics": { "captureLatencyMs": 1.6, "preprocessingLatencyMs": 0.4, "inferenceLatencyMs": 11.07,
               "postprocessingLatencyMs": 0.3, "endToEndLatencyMs": 11.87, "queueAgeMs": 0.2 },
  "fps": 20.6, "provenance": "model_inference",
  "droppedFrames": 0, "queueDepth": 0, "queueCapacity": 3,
  "modelId": "ssd-mobilenet-v1-coco", "backend": "cpu",
  "frameJpeg": "<base64 JPEG>", "frameMime": "image/jpeg"
}
```

`detections` are only ever produced by a real ONNX Runtime execution; `provenance` is
`model_inference` for every such frame (never `simulation`).

## 3. Persisted inspection workflow (Phase 3, implemented)

All records live in the local SQLite database (`backend/data/openinspect.db`, WAL). Business pages have
**no fixture fallback**: a failed call renders an explicit error state.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/tasks` | List tasks — `status`, `sourceId`, `q`, `limit` (≤200), `offset`; returns `{items, meta}` |
| POST | `/api/v1/tasks` | Create `{name, description?, sourceId?, modelId?, configuration?}` → `201` |
| GET | `/api/v1/tasks/{id}` | Task detail plus `latestRun` and `eventCount` |
| PATCH | `/api/v1/tasks/{id}` | Update name / description / sourceId / modelId (frozen once completed/cancelled) |
| DELETE | `/api/v1/tasks/{id}` | Delete a non-active task |
| POST | `/api/v1/tasks/{id}/start` | `{sourceId?, modelId?, backend?, targetFps?, queueCapacity?, loop?}` — starts the **real engine** and opens an `InspectionRun` |
| POST | `/api/v1/tasks/{id}/pause` · `/resume` | Freeze / continue the engine consumer |
| POST | `/api/v1/tasks/{id}/stop` | `{status: completed\|cancelled\|interrupted}` — finalises the run with measured stats |
| POST | `/api/v1/tasks/{id}/cancel` | Cancel a task (stops the engine if it owns it) |
| GET | `/api/v1/events` | Filtered, paginated register — `status`, `severity`, `category`, `taskId`, `runId`, `provenance`, `since`, `until`, `q`, `sort`, `limit`, `offset` |
| POST | `/api/v1/events` | Log a manual finding (`provenance=manual`) |
| GET | `/api/v1/events/{id}` | Event detail incl. evidence |
| POST | `/api/v1/events/{id}/acknowledge` | `{operator?, note?}` |
| POST | `/api/v1/events/{id}/resolve` | `{operator?, note}` — note required |
| POST | `/api/v1/events/{id}/false-positive` | `{operator?, note}` — note required |
| POST | `/api/v1/events/{id}/reopen` | Back to `open` (clears the resolution) |
| GET | `/api/v1/runs` · `/api/v1/runs/{id}` | Run list / detail with events and parent task |
| GET | `/api/v1/reports/summary?days=7` | Task/event/run aggregates, provenance counts, recent activity |
| GET | `/api/v1/reports/overview` | Overview page aggregates |
| GET | `/api/v1/reports/runs/{id}` | Single-run report (task, statistics, events, provenance note) |
| GET | `/api/v1/reports/runs/{id}/export?format=csv\|json` | Download the run report |
| GET | `/api/v1/reports/summary/export?format=csv\|json` | Download the summary |
| GET | `/api/v1/db/health` | Schema version, journal mode, tables, record counts, `quick_check` |

### Operations (Phase 4)

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/system/diagnostics` | Startup health checks (re-evaluated live), log rotation status, model registry, recent backups, version |
| GET | `/api/v1/models/registry` | Persisted model registry: status (`present`/`missing`/`mismatch`/`invalid`/`unlicensed`), `integrityOk`, `licenseOk`, `usable`, SHA-256, verification detail |
| POST | `/api/v1/models/registry/verify` | Re-verify every model file now (hash, size, decodability, licence) |
| GET | `/api/v1/backups` | List backup files with integrity status |
| POST | `/api/v1/backups` | Create a verified online snapshot (never overwrites an existing file) |
| POST | `/api/v1/backups/restore` | `{fileName, confirm: true}` — verify, keep a safety copy, swap in; restart required |

`POST /api/v1/tasks/{id}/stop` is **idempotent**: it returns
`{task, run, alreadyFinished, outcome: "stopped"|"finalised"|"no-op", reason}`. A repeat call never
changes the stored measurements, and concurrent calls are serialised per task.

Starting a task with an unusable source returns `422` with `source_unknown`, `source_missing`,
`source_unreadable`, `unsupported_format` or `decode_failed` before any run is created.

Error format is `{"detail": {"code": "...", "message": "..."}}` with 404 / 409 / 422 / 503 as
appropriate (`task_not_found`, `invalid_transition`, `engine_busy`, `note_required`,
`database_unavailable`, …).

### Persisted wire records

`TaskOut`, `RunOut`, `EventOut` mirror `backend/openinspect/schemas/business.py`; TypeScript
definitions are in `frontend/src/lib/business-types.ts`. Field-level meaning (including which run
metrics may be `null`) is documented in `docs/PERSISTENCE.md` §2 and §6.

## 4. Provenance rules (binding)

1. Any detection, measurement or metric **must** carry a `provenance` value from
   `model_inference | classical_cv | replay | simulation | fixture` (or `none` for a skipped result).
2. `model_inference` may only be emitted by the inference adapter after a real execution on decoded
   frames — never by a simulator or by replaying a recording.
3. Performance metrics are measured with `perf_counter` inside the producing process and carry the
   stage they belong to (`capture`, `preprocessing`, `inference`, `postprocessing`, `end_to_end`,
   `queue_age`).
4. A capability that is not implemented returns `null` / is absent from `/capabilities`; the UI
   renders `—` and a blocking reason rather than a placeholder number.

## 5. Types

Authoritative TypeScript definitions: `frontend/src/lib/business-types.ts` (persisted workflow),
`frontend/src/lib/vision-types.ts` (engine) and `frontend/src/lib/types.ts` (shell/system). Python
mirrors: `backend/openinspect/schemas/business.py`, `backend/openinspect/schemas/vision.py`,
`backend/openinspect/db/models.py` and `backend/openinspect/vision/types.py`.
