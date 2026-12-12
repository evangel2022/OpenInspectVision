# Screenshots — OpenInspect Vision 0.1.0

Captured with Playwright against the production single-origin server
(`http://127.0.0.1:8000`, edge service serving the built UI), 1600×1000 viewport.
Regenerate with:

```powershell
.\scripts\start.ps1 -SkipBuild          # server on :8000
cd e2e; pnpm exec playwright test screenshots.spec.ts console.spec.ts vision.spec.ts
```

## Phase 4 — release candidate

| File | Content |
|---|---|
| `19-overview-health.png` | Overview with the live *System health* panel (startup checks, model integrity, logs, disk) and build identity |
| `20-models-integrity.png` | Models & Devices with the persisted model registry (SHA-256 + licence verification) and database backup panel |

## Phase 3 — persisted inspection workflow

| File | Content |
|---|---|
| `15-inspection-persisted.png` | Inspection page: tasks persisted in SQLite, server-side filters, run history |
| `16-events-persisted.png` | Events page: persisted register with filters, disposition and detail panel |
| `17-reports-run.png` | Reports page: single-run report with measured statistics and CSV/JSON export |
| `18-overview-persisted.png` | Overview with persisted task/event counters |

## Phase 2 — real vision engine

| File | Content |
|---|---|
| `11-live-vision-image.png` | Image imported into the engine, real detections, stage timing and telemetry |
| `12-live-vision-video.png` | Video streaming: annotated frames (server-side boxes), 20+ FPS, e2e P95, detection list |
| `13-live-vision-paused.png` | Paused session (consumer frozen, state shown) |
| `14-models-benchmark.png` | Model registry, execution-provider matrix (CUDA unavailable with reason), benchmark result |

## Phase 1 — product console

| File | Content |
|---|---|
| `01-overview.png` | Overview: system status, device inventory (real), camera tiles (simulation), KPIs |
| `02-live-vision.png` | Live Vision page (Phase 1 layout, superseded by 11–14) |
| `03-inspection.png` | Inspection: task list, waypoint route map, virtual robot |
| `04-events.png` | Events: register with severity/confidence/status, filters, search |
| `05-models-devices.png` | Models & Devices (Phase 1 layout, superseded by 14) |
| `06-reports.png` | Reports: history, detail, included findings |
| `07-responsive-900.png` | Responsive layout at 900 px |
| `08-event-detail.png` | Event detail drawer with synthetic evidence |
| `09-create-task.png` | Create inspection task dialog |
| `10-offline-overview.png` | Demo-transport fallback with the edge service stopped |

Every inference-like surface carries a provenance badge (`MODEL INFERENCE`, `SIMULATION`,
`DEMO FIXTURE`). Phase 1 captures show the UI skeleton before the engine existed; Phase 2 captures
show detections produced by real ONNX Runtime executions on decoded frames.
