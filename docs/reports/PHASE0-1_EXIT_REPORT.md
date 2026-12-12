# OIV-001 · Phase 0 & Phase 1 Exit Report

| | |
|---|---|
| Project | OpenInspect Vision 0.1.0 — Edge-First Robotics Vision Platform |
| Working directory | `E:\AI-Robot\OpenInspectVision` (only location modified) |
| Report date | 2026-12-11 (Asia/Shanghai) |
| Engine | DeepSeek Harness |
| Phases covered | Phase 0 (audit & initialization), Phase 1 (UI product skeleton) |
| Verdict for Phase 0/1 scope | **PASS** (Phase 4 acceptance items owned by later phases are listed as pending, not failed) |

---

## 1. Phase 0 — Project audit & initialization

| Check | Result | Evidence |
|---|---|---|
| Working directory exists | ✔ | `E:\AI-Robot\OpenInspectVision` |
| Pre-existing user files | **None** (directory was empty) — nothing overwritten or deleted | directory listing at start |
| Files written outside the project | None (read-only toolchain inspection only) | — |
| OS / CPU / RAM / GPU | Windows 10.0.26300 · i5-14600KF (14C/20T) · 31.8 GB · RTX 5050 8 GB, driver 621.14 | `docs/reports/ENVIRONMENT_AUDIT.md` |
| Python | 3.14.4 system (rejected for the vision stack) → isolated venv on **CPython 3.12.13** | `backend/.venv` |
| Node / pnpm | Node 26.13.0, pnpm 12.9.1 | `frontend/pnpm-lock.yaml` |
| C++ toolchain | MSVC Build Tools 18.12 present; CMake/FFmpeg absent | C++ data plane deferred (OIV-001 §3) |
| Isolated environments | backend venv + frontend pnpm workspace + e2e pnpm workspace | all inside the project |
| System configuration modified | **None** | mirrors configured per project (`.npmrc`), CUDA/FFmpeg not installed |
| Git commit / push / remote | **Not performed** (out of scope) | — |

**Environment problem found and resolved:** `files.pythonhosted.org` stalls on this link (a 12.6 MB
wheel did not complete in 5 minutes). Installs were performed through the Aliyun PyPI mirror; the npm
registry mirror was already configured. Documented for third-party developers in both READMEs.

**Carried forward (non-blocking).** FFmpeg binary absent (OpenCV wheels carry their own decoder);
CUDA runtime absent so `onnxruntime` exposes only CPU/Azure execution providers — GPU support is a
Phase 2 investigation with pip-provided CUDA redistributables, never a fabricated capability; CMake
absent so no C++ module in 0.1.0.

---

## 2. Phase 1 — UI product skeleton

### 2.1 Exit criteria

| Criterion | Status | How it was verified |
|---|---|---|
| Six pages run | ✔ | Playwright: all six routes render with correct H1 and no page errors |
| Professional industrial visual quality | ✔ | Screenshots `docs/screenshots/01…10`; dark graphite + teal/blue palette, hairline panels, dense data tables, status bar, motion restrained to status indicators |
| Design system | ✔ | OKLCH token set (`styles/index.css`), 14 hand-built shadcn-style primitives, Lucide icons, Recharts available |
| Responsive layout | ✔ | Sidebar auto-collapses < 1024 px; grid reflows at md/xl; captured at 1600 px and 900 px |
| Navigation & page state | ✔ | `react-router-dom` routes, breadcrumb, active-state rail, 404 view for deep links |
| Demo vs real data clearly separated | ✔ | `DataProvenance` contract + `ProvenanceBadge` on every surface + transport indicator in the status bar |
| Every interactive control has real behaviour | ✔ | E2E suite exercises create-task/validation/start/pause, event filter/search/acknowledge/resolve, manual finding, benchmark gating, export gating, navigation, sidebar toggle. Controls whose functionality belongs to a later phase are **disabled** and carry the blocking reason instead of doing nothing. |
| Edge-first / offline-first shell | ✔ | FastAPI serves the built SPA on `127.0.0.1:8000`; fonts bundled (OFL); no external requests; stop-the-service test (`e2e/offline.spec.ts`) passes |

### 2.2 What was built

**Frontend (`frontend/`)** — React 19.3.1 · TypeScript 5.8.3 (strict) · Vite 6.4.6 · Tailwind CSS
4.3.5 · lucide-react 0.525.0 · recharts 2.15.4 · react-router-dom 7.18.7.

- Design system: `button`, `panel`, `badge`/`status-dot`, `segmented`, `progress`/`tick-meter`, `input`/
  `select`/`textarea`, `data-table`/`key-value`, `drawer`/`modal`, `toast`, `callout`/`empty-state`,
  `provenance-badge`, `readout`, `severity`/`lifecycle`, `task-status`.
- Pages:
  - **Overview** — edge status, pipelines, model state, backend count, GPU, open events; camera tiles
    (simulation); device inventory from the real service; inspection/event KPIs (simulation badges);
    runtime & offline posture.
  - **Live Vision** — viewport with synthetic virtual-camera renderer (labelled), pipeline readouts
    (`—`), detector panel, stage-timing rail, class taxonomy, detection timeline; engine actions
    disabled with an explicit Phase 2 notice. **No detections are drawn.**
  - **Inspection** — task list with status, route map rendered from waypoints, progress clock
    (simulation), virtual robot telemetry, fleet list, create-task modal with validation and
    robot-conflict detection, start / pause / resume.
  - **Events** — register with severity/confidence/status, status tabs, severity filter, search,
    detail drawer with evidence frame, attributes and disposition timeline, acknowledge/resolve/
    reopen/false-positive actions, manual finding form.
  - **Models & Devices** — model registry, backend availability matrix (live), device inventory (live),
    benchmark action that reports the honest blocking reason, hot-swap contract.
  - **Reports** — report history, report detail (counts, range, formats), included findings from the
    live simulation store, content contract for the Phase 3 generator, export buttons that report the
    blocking reason.
- Data layer: `src/lib/api.ts` (typed client, `ApiEnvelope`, `local-api` ↔ `demo-fixture` fallback),
  `types.ts` (domain model), `provenance.ts` (honesty contract), `runtime-store.ts`
  (`useSyncExternalStore`), `demo-business.ts` (single mutable simulation store), `fixtures/*` (static
  read-only fixtures), `use-api.ts` (revision-aware loading).

**Backend (`backend/`)** — FastAPI 0.167.0 · uvicorn 0.56.0 · pydantic 2.14.4 · psutil · psutil/NVML
probing · onnxruntime provider probing.

- `/api/v1/system/{health,info,device,resources,overview}`, `/api/v1/models/backends`,
  `/api/v1/capabilities`, SPA hosting with history fallback, `/healthz`.
- Loopback only; `OIV_*` settings via pydantic-settings; no database or network dependency.

**Tooling** — `scripts/start.ps1` / `scripts/start.cmd` (single-command start, `-Dev` hot-reload mode,
staleness-aware rebuild), `e2e/` Playwright workspace, README (EN/ZH), `docs/API.md`,
`THIRD_PARTY_LICENSES.md`, `LICENSE` (MIT), `.gitignore`.

### 2.3 Test results (executed on this machine)

| Suite | Command | Result |
|---|---|---|
| Backend | `backend\.venv\Scripts\python.exe -m pytest backend` | **6 passed** |
| Frontend units | `pnpm exec vitest run` (in `frontend/`) | **4 passed** |
| Type check | `pnpm exec tsc -b` | **0 errors** |
| Production build | `pnpm build` (vite build) | **success** — 410.6 kB JS (123.7 kB gzip), 44 kB CSS |
| E2E functional | `pnpm exec playwright test console.spec.ts` (dev server) | **11 passed** |
| E2E functional | `OIV_BASE_URL=http://127.0.0.1:8000 pnpm exec playwright test console.spec.ts` (production single-origin) | **11 passed** |
| E2E screenshots | `pnpm exec playwright test screenshots.spec.ts` | **7 passed** |
| Offline fallback | edge service stopped, `pnpm exec playwright test offline.spec.ts` | **1 passed** |

### 2.4 Screenshots

`docs/screenshots/01-overview.png`, `02-live-vision.png`, `03-inspection.png`, `04-events.png`,
`05-models-devices.png`, `06-reports.png`, `07-responsive-900.png`, `08-event-detail.png`,
`09-create-task.png`, `10-offline-overview.png`.

---

## 3. Honesty & governance compliance check

| Rule | Status |
|---|---|
| No static page passed off as a product | ✔ Service + interactive workflows + tests |
| No simulated data passed off as inference | ✔ Zero detections rendered; provenance badges; readouts `—`; `/capabilities` declares `visionEngine:false` |
| No unlicensed model weights in the deliverable | ✔ No weights present |
| No microservices without value | ✔ One edge service + one UI |
| No ROS, no system-level installs, no config changes | ✔ |
| No deletion of user files | ✔ (directory started empty) |
| No git commit/push/remote | ✔ |

---

## 4. Risks and reservations (non-blocking for Phase 1)

| ID | Item | Impact | Plan |
|---|---|---|---|
| R-01 | GPU inference unverified (no CUDA runtime; ORT 1.22.1 CPU wheel) | Phase 2 GPU target "when available" may resolve to *unavailable* on this machine | Phase 2: try venv-local `onnxruntime-gpu` with pip CUDA redistributables; report measured CPU numbers either way |
| R-02 | No FFmpeg binary | Video decode relies on OpenCV's bundled FFmpeg | Acceptable for Phase 2 file/stream import; revisit only if codec coverage fails |
| R-03 | Simulation data is in-memory (lost on reload) | Demo state resets between sessions | Phase 3 SQLite persistence |
| R-04 | `demo-business.ts` is a frontend-side store | Business logic temporarily duplicated in the client | Phase 3 moves it behind `/api/v1/inspection|events` (client already prefers the API) |
| R-05 | `pnpm exec tsc -b` writes `tsconfig*.tsbuildinfo` into `frontend/` | Build artifacts appear in the tree | `tsconfig.tsbuildinfo` added to `.gitignore` |
| R-06 | E2E suites assume dev server on :5173 (except the production run) | Extra manual step for contributors | Documented in both READMEs and `e2e/playwright.config.ts` |
| R-07 | Frontend bundle 410 kB (123 kB gzip) | Acceptable for a workstation app | Code-split the six pages in Phase 4 if needed |
| R-08 | No ESLint configuration yet | Style drift risk | Add in Phase 2 (the product itself is type-checked strictly) |
| R-09 | FFmpeg LGPL provenance inside OpenCV wheels + full transitive license scan | Distribution risk | Phase 4 release checklist (`THIRD_PARTY_LICENSES.md` §3/§6) |

---

## 5. Phase 2 readiness

Interfaces already in place for the vision engine: the typed client paths, `VisionSessionState` /
`Detector` / `DetectionFrame` types, `DetectionOverlay` renderer, provenance enum, stage-timing rail
layout and disabled controls with reasons. Phase 2 work: image/video import → OpenCV decode → bounded
queue → ONNX Runtime adapter → post-processing → WebSocket frame stream → performance monitor →
overlay activation, plus the license review of a redistributable lightweight ONNX detector (with the
labelled OpenCV classical-CV fallback if no model qualifies).

**Awaiting instruction for Phase 2.**
