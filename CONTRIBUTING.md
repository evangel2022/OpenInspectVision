# Contributing to OpenInspect Vision

Thanks for your interest. This is an **edge-first, offline-first** computer-vision
inspection workstation: a local ONNX Runtime vision engine, a React console and a
SQLite-persisted inspection workflow. Everything runs on one machine.

## Project values (please keep them)

1. **Honesty over polish.** Every detection, latency and FPS number must come from
   a real measurement. No placeholder metrics, no simulated data dressed up as
   inference. Data provenance (`model_inference` / `manual` / `simulation`) is
   mandatory on every record.
2. **Edge-first, no cloud.** The service binds `127.0.0.1`, works offline and has
   no telemetry. Do not add network calls to third-party services.
3. **CPU first.** The CPU path must stay complete and fast enough for a single
   stream. GPU is optional and must never be required to run the product.
4. **Licence hygiene.** No AGPL/GPL code on the default runtime path. See
   [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) and
   [`docs/GPL_BOUNDARY.md`](docs/GPL_BOUNDARY.md) before adding a dependency.
5. **Don't break what works.** Phases 1–5 are covered by 127 backend tests and 32
   end-to-end tests; a change that regresses them is not acceptable.

## Getting set up

```powershell
# 1) backend
python -m venv backend\.venv          # Python 3.12
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe scripts\fetch_models.py     # Apache-2.0 SSD MobileNet weights

# 2) frontend
cd frontend; pnpm install --allow-build=esbuild; cd ..

# 3) run
.\scripts\start.ps1
```

Model weights are **not** committed. `scripts/fetch_models.py` downloads the
reviewed Apache-2.0 SSD MobileNetV1 export and verifies its SHA-256.

## Running the checks

```powershell
backend\.venv\Scripts\python.exe -m pytest backend         # 127 tests
cd frontend; pnpm exec tsc -b; pnpm exec vitest run; cd ..  # types + unit tests
cd e2e; pnpm exec playwright test console.spec.ts vision.spec.ts business.spec.ts operations.spec.ts
```

For release-relevant changes also run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_clean_env.ps1   # isolated deployment
backend\.venv\Scripts\python.exe scripts\verify_gpl_boundary.py          # GPL gate
backend\.venv\Scripts\python.exe scripts\release_scan.py                 # secrets / paths
```

## Code layout

| Path | Responsibility |
|---|---|
| `backend/openinspect/vision/` | decode → preprocess → ONNX Runtime → postprocess, model loading, sources |
| `backend/openinspect/vision_runtime.py` | engine/session wiring, WebSocket publishing |
| `backend/openinspect/db/` | SQLite: migrations, repositories, services |
| `backend/openinspect/routers/` | REST + WebSocket API |
| `frontend/src/pages/` | the six product pages |
| `frontend/src/lib/` | typed API client, hooks, provenance helpers |
| `docs/` | API, persistence, GPL boundary, phase reports |

## Pull requests

* Keep changes focused; describe **what was measured** if the PR touches
  performance numbers.
* Add or update tests for behaviour changes (the project favours tests that use
  real SQLite files, the real model and the real HTTP app over mocks).
* Run `pytest`, `tsc -b` and the relevant Playwright suites before submitting.
* Do not commit: database files, `backend/data/`, `backend/models/*.onnx`,
  `frontend/dist/`, `artifacts/`, or any `.env`.
* Never introduce simulated values into a code path that claims to be a real
  measurement.

## Adding a model

1. Confirm the licence allows redistribution **and** commercial use; record it in
   `MODEL_LICENSES.md`.
2. Register it in `backend/openinspect/vision/catalog.py` with its file name,
   SHA-256, input size and preprocessing spec.
3. Run `POST /api/v1/models/registry/verify` — a model only becomes usable when
   the registry reports `present` with `integrityOk` and `licenseOk`.

## Reporting issues

Use the issue template (`.github/ISSUE_TEMPLATE/bug_report.md`). Please include
the build identity shown on the Overview page (version, phase, commit, ONNX
Runtime version) and the output of `GET /api/v1/system/diagnostics`.
