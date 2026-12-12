# OpenInspect Vision 0.1.0

**Edge-First Robotics Vision Platform — Industrial Intelligence Workstation**

**Created by Lei Meng** · **Contact: [evangel2022@163.com](mailto:evangel2022@163.com)**

> A robot-ready vision inspection platform for industrial sites: run real object detection on live
> or recorded camera feeds, review what the model saw, track findings through an inspection workflow,
> and export the evidence — entirely on one offline edge machine.

![ANYmal inspection robot walking through a high-voltage substation](docs/assets/readme/inspection-robot-anymal.jpg)

<sub>Photo: **Cvoellmy**, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Anymal-robot-inspection-power-grid.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) — downscaled to 2000 px wide, full frame retained, no crop. **Illustrative scene only: this is *not* a robot OpenInspect Vision controls or integrates with.** See [image credits](docs/assets/readme/IMAGE_CREDITS.md).</sub>

OpenInspect Vision is an open, offline-capable platform for autonomous inspection: a professional
industrial console, a real local computer-vision engine (OpenCV + ONNX Runtime), and an inspection
workflow (routes → tasks → events → evidence → reports) that runs entirely on one machine.

| | |
|---|---|
| **Version** | 0.1.0 (pre-release) |
| **Status** | **Phase 4 complete — release candidate 0.1.0** (vision engine + persisted workflow + hardened runtime) |
| **Positioning** | Edge-First · Offline-First · ROS-Free · Model-Agnostic · Performance-First |
| **License** | MIT (code). Model weights: Apache-2.0, verified in [MODEL_LICENSES.md](MODEL_LICENSES.md) |
| **Author** | **Lei Meng** — [evangel2022@163.com](mailto:evangel2022@163.com) |

> **Honesty contract.** Every record carries a provenance value — `model_inference`, `manual` or
> `simulation`. Detections and inspection events are written from real ONNX Runtime executions on
> decoded frames; operator findings are marked `manual`; demo seed data is marked `simulation`.
> Missing measurements are stored as `null`, never estimated.

---

## See it running

![Live Vision running real detection on a real 1080p street video](docs/assets/readme/02-live-vision-real-scene.png)

*Live Vision on a **real 1080p street video** (CC0, Wikimedia Commons) with the real CPU detector:
5 `person` detections at 0.60–0.97 confidence, 15.0 processing FPS, 38.0 ms end-to-end P95, per-stage
timing and the bounded-queue state. The boxes are drawn by the server from ONNX Runtime output — they
are not mocked up. Screenshot captured from a running instance; see
[image credits](docs/assets/readme/IMAGE_CREDITS.md).*

| Overview | Inspection |
|---|---|
| ![Overview of the running system](docs/assets/readme/01-overview.png) | ![Inspection tasks and runs](docs/assets/readme/03-inspection.png) |

| Events | Reports |
|---|---|
| ![Inspection events with handling state](docs/assets/readme/04-events.png) | ![Inspection reports and statistics](docs/assets/readme/05-reports.png) |

All five screenshots come from the same live instance (real SQLite rows, real inference runs).
`screenshots/` keeps the historical OIV-007 set; several of those use the project's **synthetic**
demo media and are no longer embedded here.

---

## What it does

| Capability | What you get |
|---|---|
| **Live vision** | Real ONNX Runtime inference on images and video, streamed to the console over WebSocket |
| **Inspection workflow** | Routes → tasks → runs → events, all persisted in SQLite |
| **Evidence & reporting** | Per-run reports with CSV/JSON export, statistics over event categories |
| **Edge-first** | Runs fully offline on one machine, no cloud service and no ROS dependency |

---

## Architecture at a glance

```
camera / file ──► SourceManager ──► bounded queue ──► InferenceWorker ──► Detector (ONNX Runtime, CPU)
                                          │                                      │
                                          └────────── VideoPipeline ─────────────┘
                                                          │
                            FastAPI REST + WebSocket ◄────┴────► SQLite (tasks, runs, events, reports)
                                                          │
                                                   React console (Vite)
```

The engine is model-agnostic: a detector adapter wraps ONNX Runtime, and the registry verifies
weights (SHA-256) and licence before a model can be loaded.

---

## Product screenshots

The full historical set is in [`docs/screenshots/`](docs/screenshots/).

### Live Vision — real-time inference

The Live Vision screenshot at the top of this page is the primary example: a **real 1080p street
video** processed by the real CPU detector, showing 5 `person` detections, the measured processing
FPS, inference latency, end-to-end P95 and the queue state.

### Inspection — persisted tasks and runs

![Inspection page with a persisted SQLite task](docs/screenshots/15-inspection-persisted.png)

*Tasks stored in the local SQLite database with server-side filters, the selected task's detail
(provenance `manual`) and the measured run history.*

### Events — the inspection register

![Events page with persisted inspection events](docs/screenshots/16-events-persisted.png)

*Real inference events (`MODEL INFERENCE`) alongside operator findings (`MANUAL ENTRY`), with
severity, disposition state, filters, pagination and a detail panel.*

### Reports — measured results and export

![Reports page with a single-run report](docs/screenshots/17-reports-run.png)

*Per-run report with the measured statistics (frames, FPS, P95 inference and end-to-end latency), the
source/model used, and the CSV / JSON export buttons.*

### Models & Devices — verification and CPU inference

![Models & Devices with the model registry and provider matrix](docs/screenshots/20-models-integrity.png)

*The persisted model registry with integrity/licence verification, the execution-provider matrix (CPU
available; CUDA/TensorRT/OpenVINO reported as unavailable with the reason) and the database backup
panel.*

### More views

| Screen | What it shows |
|---|---|
| [System health](docs/screenshots/19-overview-health.png) | Startup checks, model directory, database and disk status on the Overview page |
| [Paused session](docs/screenshots/13-live-vision-paused.png) | The pipeline paused with the frame held and the state shown |
| [Model benchmark](docs/screenshots/14-models-benchmark.png) | Cold-start vs warm inference measurements |
| [Responsive layout](docs/screenshots/07-responsive-900.png) | The console at a 900 px window width |
| [Offline mode](docs/screenshots/10-offline-overview.png) | The console running with the edge service stopped |

> Some legacy images under `docs/screenshots/` were taken with the project's **synthetic** demo media
> (`demo-synthetic.mp4`, `demo-scene-wide.png`). Those are procedurally rendered scenes, **not**
> real-world footage, and are deliberately **not** embedded in this README. See
> [image credits](docs/assets/readme/IMAGE_CREDITS.md) for the provenance of every image.

## What works today (Phase 4 — release candidate)

### Runtime hardening (Phase 4)

- **Idempotent stop** — stopping an already finished run returns a stable
  `{alreadyFinished: true, outcome: "no-op"}` and never mutates the measured summary. Concurrent stop
  requests are serialised per task, so statistics cannot be zeroed nor a terminal task moved back to
  an active state.
- **Input pre-flight** — a task refuses to start when its source is unknown, deleted, unreadable, of an
  unsupported format or not decodable, returning a structured 4xx (`source_unknown` /
  `source_missing` / `source_unreadable` / `unsupported_format` / `decode_failed`) and creating no run.
  A file deleted *while running* is handled without crashing the service.
- **Persisted model registry** — each start re-verifies every model (existence, size, SHA-256 against
  the reviewed hash, ONNX decodability, licence review) and stores the result in SQLite (schema v2).
  A missing, modified or unlicensed weight file is never reported as usable; load history is recorded
  but never used to pretend a model is loaded after a restart.
- **Startup health checks** — data directory, database (WAL + `quick_check`), input directory, model
  directory, vision engine, log directory and disk space; shown live on the Overview page and through
  `GET /api/v1/system/diagnostics`.
- **Structured logging with rotation** — `timestamp LEVEL module message key=value` lines carrying
  `task_id`, `run_id`, `error_code`; 5 MiB × 5 rotating files under `backend/data/logs/` with a
  disk-space guard that disables file logging rather than filling the disk.
- **Database backup / restore** — verified online snapshots (`VACUUM INTO`) that never overwrite an
  existing backup; restore requires explicit confirmation, keeps a safety copy of the current database
  and rejects corrupt or foreign files before touching anything.
- **Graceful shutdown** — tasks finalised as `interrupted`, pipeline threads joined, capture handles
  released, WebSocket clients notified and closed, database connections closed.
- **Unified API errors** — every failure is `{"detail": {"code", "message"}}` (404/409/422/503/500), so
  the UI can always show an actionable reason.
- **One-command start** — `scripts\start.ps1` / `start.cmd` run a pre-flight (Python, packages, data
  directory, model weights, free port) and never kill other processes; a busy port is reported together
  with the URL of the running instance. Data, models and code live in separate directories.

### Licence posture

The GPL components bundled in the PyAV wheel (libx264/libx265) are **not loaded** in the default
configuration: the H.264 stream encoder is lazy and additionally requires `OIV_ALLOW_GPL_CODECS=1`
on top of `OIV_STREAM_CODEC=h264`. The default stream uses OpenCV's JPEG encoder. Evidence is recorded
in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) and [MODEL_LICENSES.md](MODEL_LICENSES.md).

### Persisted inspection workflow (SQLite, Phase 3)

- **Local SQLite database** (`backend/data/openinspect.db`, WAL, versioned migrations) — nothing leaves
  the machine, no server, no cloud.
- **Inspection tasks** — create, edit, list/filter/search, start / pause / resume / stop / cancel with an
  enforced state machine and duplicate protection. History survives a restart; a task that was active
  when the service stopped comes back as **interrupted**, never as a phantom "running" task.
- **Detection events** — the real inference pipeline persists only *business-relevant* detections
  (confidence ≥ 0.60, severity bands, 30 s per-label debounce, max 2 per frame, unique dedupe key).
  Operators acknowledge, resolve, mark false-positive and reopen, with note + operator + time stored.
  A 450-frame clip produces a handful of events, never one per frame.
- **Run summaries** — measured frames, dropped frames, FPS and P95 latencies taken from pipeline clocks;
  anything that cannot be measured stays `null`.
- **Reports & export** — aggregates, single-run reports, and **CSV / JSON downloads** whose content is
  verified against the database by tests.
- **Every page is real** — Overview, Inspection, Events and Reports read the persisted API; no page
  silently falls back to demo records.

### Vision engine (Phase 2 — real, local, offline)

- **Import images and videos** (JPEG/PNG/BMP/WebP/TIFF, MP4/MOV/AVI/MKV/M4V/WebM) with format, size,
  decodability and dimension validation.
- **Bounded-queue pipeline** — capture → preprocess → ONNX Runtime inference → postprocess → publish.
  Queue depth is bounded (default 3, 1–64); a slow consumer drops the *oldest* frame and counts it.
- **Real model inference** — SSD MobileNetV1 COCO (Apache-2.0) on CPU, ~11 ms per 640×426 frame on the
  reference machine; model-agnostic adapter layer (`ModelLoader`, `InferenceEngine`,
  `ExecutionProviderManager`, `ModelMetadata`, `InferenceResult`, `InferenceMetrics`).
- **Pause / resume / stop** with deterministic resource release.
- **WebSocket results** (`/ws/vision`) with reconnect replay and drop-oldest delivery per client.
- **Live Vision workstation** — annotated viewport, detection list, FPS and latency readouts, stage
  timings, session panel, latency timeline, source manager, model panel.

### Product console & service

- **Six complete pages** — Overview, Live Vision, Inspection, Events, Models & Devices, Reports.
- **Industrial design system** — dark graphite surfaces, teal accents, responsive layout, status bar.
- **Loopback-only FastAPI service** that also serves the built UI as a single origin.
- **Typed API contract** with an explicit transport switch (`local-api` vs `demo-fixture`).
- **Offline behaviour** — everything binds to `127.0.0.1`; fonts are bundled; no telemetry or CDN calls.

### Measured performance (reference machine — see `docs/reports/PERFORMANCE_REPORT.md`)

| Metric | Target | Reference measurement |
|---|---|---|
| Single-stream processing | ≥ 15 FPS | ≈ 20 FPS (640×426 source, CPU inference) |
| End-to-end latency P95 | ≤ 100 ms | ≈ 40–60 ms |
| Queue | bounded | depth ≤ 3, zero unbounded growth |
| Stability | 30 min | 30-minute run completed without errors |

These are measurements on one reference machine, not a guarantee for other hardware.

## Not implemented yet (and clearly labelled in the UI)

| Capability | Phase | Current behaviour |
|---|---|---|
| HTML / PDF report export | later | CSV / JSON only in 0.1.x |
| Multi-user auth / permissions | out of 0.1.x scope | single local operator |
| GPU (CUDA) inference | optional, later | reported as *unavailable*: the installed ONNX Runtime has no CUDA provider and no CUDA runtime is present. CPU inference is complete. |
| Live camera / RTSP | out of 0.1.x scope | file-based sources only |

---

## Quick start (Windows)

### Requirements

- **Windows 10/11**, Node.js ≥ 20, pnpm ≥ 9
- **Python 3.12** (the vision stack is verified on 3.12)
- Internet is only needed once, to install dependencies and fetch the model weights; afterwards everything runs offline.

### Install (once)

```powershell
# Enter the cloned repository (any location works — the commands below are relative).
cd OpenInspectVision

# 1) Backend: isolated venv + pinned dependencies.
#    Use the Python 3.12 launcher already on PATH, or point -Path at any 3.12 install.
$py312 = (Get-Command py -ErrorAction SilentlyContinue)
if ($py312) { & py -3.12 -m venv backend\.venv }
else        { python -m venv backend\.venv }   # python must be 3.12
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2) Model weights (licence-reviewed, SHA-256 verified)
backend\.venv\Scripts\python.exe scripts\fetch_models.py

# 3) Frontend build
cd frontend; pnpm install --allow-build=esbuild; pnpm build; cd ..

# 4) Optional: Playwright browser for the E2E suite
cd e2e; pnpm install
$env:PLAYWRIGHT_DOWNLOAD_HOST='https://registry.npmmirror.com/-/binary/playwright'
pnpm exec playwright install chromium; cd ..
```

> Network notes: `registry.npmmirror.com` (npm) and the Aliyun PyPI mirror were used on the
> reference machine. Add `--index-url https://mirrors.aliyun.com/pypi/simple/` to pip if needed.
> `fetch_models.py` automatically falls back to `hf-mirror.com` when huggingface.co is blocked.

### Run

```powershell
.\scripts\start.ps1              # pre-flight + build if stale + serve on http://127.0.0.1:8000
.\scripts\start.ps1 -Check       # pre-flight only (exit code 0 = ready to run)
.\scripts\start.ps1 -Port 8123   # another port — the script never kills other processes
.\scripts\start.ps1 -Open        # open the browser once the service is ready
.\scripts\start.ps1 -Dev         # backend :8000 + Vite hot-reload dev server :5173
.\scripts\start.cmd              # same, from cmd.exe
```

The script runs a pre-flight (Python version, packages, data directory, model weights, free port),
prints the local URL plus the data/model/log directories, and stops cleanly on Ctrl+C. A busy port is
reported with the URL of the running instance instead of killing anything. On failure it writes
`artifacts/startup/start-<timestamp>.log` with the full diagnosis. It never creates a Windows
service, scheduled task, registry entry or autostart item.

Open **http://127.0.0.1:8000**. The status bar must read `api-connected · transport: local-api`, the
Live Vision header shows `ssd-mobilenet-v1-coco`, and the Overview page shows a green *System health*
badge. Try it:

1. **Live Vision → Import image / video** (demo stills in `assets/vision/samples_synthetic/`, demo clip in
   `assets/generated/demo-synthetic.mp4`).
2. Press **Start processing** — annotated frames, detections, FPS and latencies stream in live.
3. **Inspection → New task** → pick the source → **Start** — a real run with measured statistics.
4. **Events** — inspection events persisted from real detections; acknowledge, resolve, mark as
   false positive.
5. **Models & Devices** — model integrity (SHA-256 + licence), back up the database, run a benchmark.
6. **Reports** — per-run report and CSV/JSON export.

### Verify

```powershell
# Backend: 127 tests (vision engine + SQLite + Phase 4 runtime hardening)
backend\.venv\Scripts\python.exe -m pytest backend

# Frontend: unit tests, typecheck, build
cd frontend; pnpm exec vitest run; pnpm exec tsc -b; pnpm build; cd ..

# UI end-to-end (service running on :8000)
cd e2e; pnpm exec playwright test console.spec.ts vision.spec.ts business.spec.ts operations.spec.ts; cd ..

# Phase 4 evidence
powershell -ExecutionPolicy Bypass -File scripts\verify_clean_env.ps1   # isolated deployment, 12 steps
powershell -ExecutionPolicy Bypass -File scripts\verify_offline.ps1     # console without the edge service
backend\.venv\Scripts\python.exe scripts\inference_evidence.py        # inference -> persisted events -> export
backend\.venv\Scripts\python.exe scripts\benchmark.py --label perf --seconds 1800 --loop  # 30-min run
```

Restart-persistence evidence (restart the service between the two phases):

```powershell
backend\.venv\Scripts\python.exe scripts\restart_evidence.py before
# ... restart the service ...
backend\.venv\Scripts\python.exe scripts\restart_evidence.py after
```

### Backup and restore

```powershell
# via the UI: Models & Devices → Database backup → "Back up now"
# or the API:
curl -X POST  http://127.0.0.1:8000/api/v1/backups
curl          http://127.0.0.1:8000/api/v1/backups
curl -X POST  http://127.0.0.1:8000/api/v1/backups/restore -H "Content-Type: application/json" ^
     -d "{\"fileName\": \"openinspect-20261212T000000000000Z.db\", \"confirm\": true}"
```

Backups are written to `backend/data/backups/` and never overwrite an existing file. A restore
requires `confirm: true`, keeps a pre-restore safety copy of the live database, verifies the
candidate file first, and needs a service restart. Full procedure: [docs/PERSISTENCE.md](docs/PERSISTENCE.md).

## Repository layout

```
OpenInspectVision/
├─ frontend/                  React 19 + TypeScript + Vite 6 + Tailwind 4 console
│  └─ src/
│     ├─ components/ui/       design-system primitives (shadcn-style, hand-rolled)
│     ├─ components/layout/   app shell, sidebar, header, status bar
│     ├─ components/vision/   demo scene, detection overlay renderer
│     ├─ pages/               six product pages
│     ├─ lib/                 typed API client, types, vision hooks (WS), provenance, fixtures
│     └─ styles/index.css     design tokens (OKLCH), typography, motion
├─ backend/                   FastAPI edge service + vision engine (Python 3.12)
│  ├─ openinspect/vision/     engine, loader, providers, detectors, sources, pipeline, h264
│  ├─ openinspect/db/         SQLite: database, migrations, repositories, services, seed
│  ├─ openinspect/routers/    REST + WebSocket routers
│  ├─ openinspect/schemas/    Pydantic wire models
│  ├─ models/                 model weights (fetched, hash-verified, not committed)
│  └─ tests/                  unit + integration tests (real model where available)
├─ assets/
│  ├─ vision/samples_synthetic/  generated demo scenes (MIT, see LICENSE.json)
│  └─ generated/              demo video (regenerable via scripts/make_demo_video.py)
├─ e2e/                       Playwright functional checks + screenshots
├─ docs/
│  ├─ reports/                environment audit, performance report, phase exit reports
│  ├─ screenshots/            captured console screenshots
│  └─ API.md                  API contract (REST + WebSocket)
├─ scripts/                   start.ps1/cmd, fetch_models, make_demo_video, smoke_vision, benchmark
├─ MODEL_LICENSES.md          model license audit (weights, code, data, rejection reasons)
├─ THIRD_PARTY_LICENSES.md    dependency + asset license inventory
├─ LICENSE                    MIT
└─ README.zh-CN.md            中文说明
```

## Architecture (Phase 4)

```
┌──────────────────────────── Browser: single origin http://127.0.0.1:8000 ───────────────────────────┐
│  React console ─ typed API client   →  REST /api/v1/*     (envelope: {data, transport, generatedAt}) │
│                ─ WebSocket client   ←  WS /ws/vision      (real inference frames)                    │
└───────────────────────────────────────┬─────────────────────────────────────────────────────────────┘
                                        │
┌───────────────────────────────────────▼─────────────────────────────────────────────────────────────┐
│  FastAPI edge service (loopback only)                                                              │
│   REST routers  ·  WS hub (drop-oldest, reconnect replay)  ·  static UI                             │
│                                                                                                    │
│  BusinessRuntime        tasks · events · runs · reports  ◄── BusinessListener (event policy)       │
│  ModelRegistry (SHA-256 + licence) · BackupManager · health checks · structured logs               │
│   SQLite (WAL, migrations v1) ── repositories ── services (state machines, dedupe, summaries)      │
│                                                                                                    │
│  VisionRuntime                                                                                     │
│   SourceStore (validated images/videos)                                                            │
│   VideoPipeline:  producer ──► bounded queue (drop-oldest) ──► consumer                              │
│                    │ decode        │ capacity 1..64           │ preprocess → InferenceEngine (ORT) │
│                    ▼               ▼                          ▼ postprocess → annotate → encode     │
│                  frame packet   queue_age metric            FrameResult ──► WS hub                  │
│                                                              └─► BusinessListener ──► SQLite events  │
│   InferenceEngine (ModelLoader · ExecutionProviderManager · InferenceMetrics)                       │
│     └─ ONNX Runtime · CPUExecutionProvider (CUDA reported when actually available)                 │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Model & license policy

Only models whose **code, weights, training data and dependencies** pass review are shipped
([MODEL_LICENSES.md](MODEL_LICENSES.md)). The bundled detector is Apache-2.0. **YOLO / Ultralytics
weights are AGPL-3.0 and are explicitly rejected** for this MIT product. To use a different
SSD/SSDLite ONNX export, place it in `backend/models/` and register it in
`backend/openinspect/vision/catalog.py`.

## Configuration

Environment variables (all optional, prefix `OIV_`):

| Variable | Default | Meaning |
|---|---|---|
| `OIV_PORT` | `8000` | HTTP/WebSocket port (loopback only) |
| `OIV_MODELS_DIR` | `backend/models` | Model weights directory |
| `OIV_INFERENCE_THREADS` | `4` | ONNX Runtime intra-op threads (see the performance report — thread count matters a lot on this CPU) |
| `OIV_STREAM_CODEC` | `jpeg` | Stream frame encoding (`jpeg`, or `h264` — requires the opt-in below) |
| `OIV_ALLOW_GPL_CODECS` | unset | Must be `1` to enable the GPL-licensed libx264 encoder path |
| `OIV_LOG_LEVEL` | `INFO` | Log level (`DEBUG` … `ERROR`); files rotate at 5 MiB × 5 |
| `OIV_DATABASE_PATH` | `<data_dir>/openinspect.db` | SQLite database file (must stay under the project) |
| `OIV_EVENTS_MIN_CONFIDENCE` | `0.60` | Minimum detection score that can become an inspection event |
| `OIV_EVENTS_MIN_INTERVAL_SEC` | `30` | Per-label debounce window inside one run |
| `OIV_SEED_DEMO_DATA` | `0` | Seed demo records (`provenance=simulation`) on an empty database |

## Author

**Lei Meng** — [evangel2022@163.com](mailto:evangel2022@163.com)

## License

Code: MIT (see [LICENSE](LICENSE)). Third-party components: [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
Models: [MODEL_LICENSES.md](MODEL_LICENSES.md).
