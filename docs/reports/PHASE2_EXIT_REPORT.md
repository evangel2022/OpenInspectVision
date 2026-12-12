# OIV-002 · Phase 2 Exit & Acceptance Report — Vision Engine

| | |
|---|---|
| Project | OpenInspect Vision 0.1.0 — Edge-First Robotics Vision Platform |
| Phase | Phase 2 — Vision Engine (OIV-002) |
| Working directory | `E:\AI-Robot\OpenInspectVision` (only location modified) |
| Date | 2026-12-11/12 (Asia/Shanghai) |
| Engine | DeepSeek Harness |
| Verdict | **PASS_WITH_RESERVATIONS** — the CPU visual pipeline (image/video → decode → preprocess → bounded queue → ONNX Runtime inference → postprocess → WebSocket → UI) works end-to-end with a real, license-reviewed model and meets the 15 FPS / 100 ms P95 targets. Two non-blocking reservations are recorded in §7 (GPU inference unavailable on this machine; stream frames are JPEG because standalone H.264 access units are not browser-decodable). |

---

## 1. Read-only audit of Phase 1 (done first)

Reviewed without modification: `frontend/src/lib/{api,types,provenance,runtime-store}.ts`, the six
pages, `backend/openinspect/{app,config,system_info}.py`, `docs/reports/PHASE0-1_EXIT_REPORT.md`.
The Phase 1 contracts were **extended, not replaced**:

- `ApiEnvelope` and the `local-api` / `demo-fixture` transport split are unchanged.
- Business pages keep their simulation fixtures (Phase 3 owns persistence); no Phase 1 page lost
  functionality. The two Phase 1 E2E assertions that described the *absence* of a vision engine were
  updated to describe its presence (they are expectations, not features).
- The design system was reused for the upgraded pages.

---

## 2. What was delivered (OIV-002 §2 scope)

### P0-1 Vision input
- File import for images and videos through `POST /api/v1/vision/sources` (multipart).
- Format allow-list, size limits, empty-file rejection, decode validation, dimension limits; every
  failure returns `{code, message}` (`unsupported_format`, `empty_file`, `decode_failed`, `toobig`).
- Sources persisted under `backend/data/uploads/<id>/`, listed and deletable (409 while in use).
- Processing start / pause / resume / stop via REST; the UI exposes the same controls.
- Real camera / RTSP / robot input is **out of scope** as required; there is no such code path.

### P0-2 Pipeline (`backend/openinspect/vision/pipeline.py`)
- Producer (capture/decode) → **bounded `queue.Queue(maxsize=1..64)`** → consumer (preprocess →
  inference → postprocess → annotate → encode → publish).
- **Drop-oldest** policy when full (counted in `framesDropped`); the producer never blocks.
- Producer pacing to `targetFps` (default 20) so file bursts do not decay into stale frames.
- Pause holds the consumer; stop bumps a session generation so in-flight frames are discarded, then
  joins threads, releases the capture handle, drains the queue.
- Per-stage timing with `time.perf_counter` (capture, preprocessing, inference, postprocessing,
  end-to-end, queue age).
- Errors in either thread are reported to the UI (`error` WS message + session `error` state).

### P0-3 ONNX Runtime abstraction (`backend/openinspect/vision/`)
| Required interface | Implementation |
|---|---|
| `ModelLoader` | `loader.py` — magic-byte, size, SHA-256 verification; ONNX signature inspection; declarative preprocessing spec |
| `InferenceEngine` | `engine.py` — session lifecycle, hot-swap, unload, run, benchmark, error containment |
| `ExecutionProviderManager` | `providers.py` — provider probe, auto-selection, explicit CPU fallback with warnings |
| `ModelMetadata` | `loader.py` — inputs/outputs, dtype, layout, input size, producer, sha256 |
| `InferenceResult` | `engine.py` — detections, per-stage ms, provenance, model/backend, error |
| `InferenceMetrics` | `engine.py` — count/avg/min/max/p50/p95/p99/std over a rolling window |

CPU is complete and is the default. CUDA is enabled only if `CUDAExecutionProvider` is actually present
in the installed runtime; on this machine it is not, and the API/UI say so (§7 R-01). No OS, driver or
environment changes were made to force GPU support.

### P0-4 Real model
- **SSD MobileNetV1 COCO**, Apache-2.0, 29.46 MB, SHA-256 pinned; fetched by
  `scripts/fetch_models.py` (never at runtime). License audit in **`MODEL_LICENSES.md`**.
- YOLO/Ultralytics weights were evaluated and **rejected (AGPL-3.0)**; the audit records the reason.
- No self-written detector code: only decoding + per-class NMS for the TF Object Detection output
  format, verified against a real image set (bear 0.99, stop sign 0.99, person 0.88, tv 0.83, …).
- Model-agnostic: a second SSD/SSDLite export can be registered without code changes; incompatible
  raw-predictor exports are rejected at load time with an explicit message.

### P0-5 WebSocket (`/ws/vision`)
- Messages: `hello`, `snapshot`, `state`, `frame`, `error`, `pong`.
- `FrameOut` carries `frameId`, `timestamp`, `sourceId`, `inferenceStatus`, `detections`,
  `inferenceLatencyMs`, `endToEndLatencyMs`, `fps`, `provenance`, plus all stage metrics, queue depth,
  dropped frames, model id, backend.
- Reconnect: snapshot + last frame replayed; client auto-reconnects with exponential backoff.
- A slow/disconnected client cannot grow server memory (one-slot latest-frame mailbox, drop-oldest
  counted in hub stats).
- Backend errors are pushed explicitly as `error` messages; the UI shows them in a callout.

### P0-6 Live Vision UI
Rebuilt on the Phase 1 design system: annotated viewport (real frames), annotated/HUD render modes,
detection list with confidence bars, processing FPS with target hint, e2e P95 with target hint,
inference average, queue age, state badge, queue depth / dropped / processed counters, stage-timing
bars, session panel, latency timeline, source manager (import / select / delete), model panel with
provider warnings. Pause/Resume/Stop work; import validation errors are surfaced as toasts.

`Models & Devices` was upgraded to the real engine: registry (license, SHA-256, signature), provider
matrix, live latency percentiles, load / unload / hot-swap, benchmark with cold vs warm comparison.

---

## 3. Acceptance matrix (OIV-002 §6)

| # | Acceptance item | Result | Evidence |
|---|---|---|---|
| 1 | Image input works | ✔ | `vision.spec.ts` "import image, process, receive real detections"; `test_vision_api.py` |
| 2 | Video input works | ✔ | `vision.spec.ts` video test; `/vision/sources` returns 1280×720 · 25 fps · 450 frames |
| 3 | OpenCV decoding works | ✔ | capture probe (~1.3 ms/frame at 720p), pipeline capture metrics |
| 4 | CPU inference runs for real | ✔ | detections from a real image set; `test_image_end_to_end_over_websocket` asserts `provenance=model_inference` and non-empty boxes |
| 5 | Model loading works | ✔ | auto-load at startup (1.4–7.4 s), load/unload/switch endpoints tested |
| 6 | Result overlay works | ✔ | server-side annotated JPEG drawn with `cv2`; UI screenshot `12-live-vision-video.png` shows labelled boxes |
| 7 | WebSocket works | ✔ | `smoke_vision.py`, `test_image_end_to_end_over_websocket`, UI live stream |
| 8 | FPS statistics are real | ✔ | measured in the worker from publish intervals; shown in UI and `/vision/session` |
| 9 | Latency statistics are real | ✔ | `perf_counter` per stage; P95 from rolling window |
| 10 | Queue is bounded | ✔ | `test_queue_capacity_is_enforced…`, `queueMaxDepth ≤ 3` in all runs |
| 11 | Stop / restore works | ✔ | pause/resume/stop E2E and deterministic lifecycle tests |
| 12 | Runs offline | ✔ | service binds loopback, no runtime network calls; model fetched once at install |
| 13 | Automated tests (P0) pass | ✔ | 40 backend tests, 4 E2E vision tests, 11 console E2E tests, 4 frontend unit tests |
| 14 | 30-minute stability | ✔ | `scripts/benchmark.py --seconds 1800 --loop`: 35,936 frames, 19.96 FPS, 0.19 % dropped, no errors; see `PERFORMANCE_REPORT.md` §4 |

GPU inference is explicitly **not** a blocker for this phase; the CUDA situation is reported in §7.

---

## 4. Test results (final run)

| Suite | Command | Result |
|---|---|---|
| Backend (unit + integration, real model) | `pytest backend/tests` | **40 passed** |
| Frontend unit | `vitest run` | 4 passed |
| Frontend typecheck | `tsc -b` | 0 errors |
| Production build | `pnpm build` | success |
| End-to-end vision | `playwright test vision.spec.ts` | **4 passed** |
| Console regression | `playwright test console.spec.ts` | **11 passed** |
| HTTP + WS smoke | `python scripts/smoke_vision.py` | OK (real detections, video stream) |
| Benchmark | `python scripts/benchmark.py` | see `PERFORMANCE_REPORT.md` |

Backend test inventory: system API (6), model/preprocessing/decoder units (~10), pipeline queue policy
(5), deterministic lifecycle (3), vision REST + WebSocket integration (13 incl. error paths,
pause/resume, benchmark, model switch, CUDA fallback).

---

## 5. Performance (summary — full report in `docs/reports/PERFORMANCE_REPORT.md`)

| Target | Measured | Verdict |
|---|---|---|
| ≥ 15 FPS single stream | **19.96 FPS over 30 min** (35,936 frames / 1,800 s); 20.9 FPS average | MET |
| e2e P95 ≤ 100 ms | **58.7 ms over 30 min**, 42.4 ms in the 60 s warm run | MET |
| Bounded queue | max depth 3 / capacity 3 | MET |
| No sustained memory growth | 30-min run: service RSS +1.8 MB total, no upward trend; dedicated 10-min load probe in `artifacts/perf/memory-10min.json` | MET |
| 30 min stability | 1800.4 s continuous, session `running` in every sample, no errors/restarts | MET |

Inference: ~10 ms isolated / ~20–29 ms under full pipeline load (CPU, 4 ORT threads). Cold start
(session creation + warm-up) 1.4–7.4 s; benchmark reports cold 15.4 ms vs warm 12.5 ms per inference
(80.2 FPS equivalent on a single frame). ONNX Runtime was upgraded 1.22.1 → 1.32.0 because 1.22.1 took
46–78 s per session and 0.7–1.6 s per inference on this machine.

---

## 6. Architecture boundary (OIV-002 §4)

Python remains the implementation language; **no C++ module was added**. The benchmark shows the
bottleneck is CPU/ORT thread contention and the browser transport, not the Python control layer:
capture (1.3 ms), preprocessing (0.3 ms), postprocess (0.3 ms) and encode (~2–4 ms) are negligible
next to inference (~10 ms isolated / ~29 ms contended). A C++ data plane would therefore have no
measurable benefit at this stage — recorded here per the task requirement.

---

## 7. Reservations / risks (non-blocking)

| ID | Item | Impact | Plan |
|---|---|---|---|
| R-01 | **CUDA inference unavailable.** The installed `onnxruntime` 1.32.0 (CPU wheel) has no `CUDAExecutionProvider`; no CUDA runtime is installed. Attempting the GPU path would require changing system/runtime state, which the task forbids. | GPU is not exercised; the product correctly reports "GPU detected (RTX 5050) but no CUDA provider" in API and UI. | Optional Phase 3 task: try a venv-local `onnxruntime-gpu` + pip CUDA redistributables and measure. CPU path is complete and meets targets. |
| R-02 | **Stream frames are JPEG.** Per-frame H.264 access units (PyAV) were implemented and are ~57% smaller, but browsers cannot decode standalone access units; a proper MP4-fragment muxer is out of scope for this phase. | Larger WS payloads (~57 KB/frame at 640×426 q50); at 20 fps that is ~1.1 MB/s over loopback, well within budget and measured to sustain 20 fps. | H.264 encoder kept behind `OIV_STREAM_CODEC=h264`; a fMP4 muxer is a candidate optimisation. |
| R-03 | **SSD MobileNet v1 (COCO) is a general detector, not an inspection model.** | No inspection-specific classes (spills, PPE status) — the model detects COCO objects only (person, chair, tv, book, …). | Model-agnostic loader allows operators to register an inspection model; inspection semantics arrive with Phase 3 rules. |
| R-04 | **Machine-specific performance sensitivity.** ORT with default threads (20) is ~8× slower than 4 threads on this CPU; the default is now 4, overridable via `OIV_INFERENCE_THREADS`. A background Chrome GPU process consumed 12 logical CPUs and was stopped (with operator approval) before the official measurements. | Numbers are reproducible only on an idle-ish machine. | Documented in the performance report; benchmark records the environment. |
| R-05 | **Model load time at startup.** 1.4–7.4 s before the service starts accepting requests. | Startup is not instant. | Acceptable; session is loaded once and re-used across sessions. |
| R-06 | **Demo media licensing.** Demo stills are COCO val2017 images (per-image Flickr licenses) used only as test/demo inputs, excluded from the product runtime. | Not a product asset. | Recorded in `assets/vision/samples/licenses.json`; regenerable with own footage. |
| R-07 | **Background Chrome processes** keep respawning on this host and affect timings. | Performance variability. | Not touched beyond the approved process; benchmark includes environment data. |

---

## 8. Commands for reviewers

```powershell
.\scripts\start.ps1 -SkipBuild                       # serve on http://127.0.0.1:8000
backend\.venv\Scripts\python.exe -m pytest backend   # 40 tests
backend\.venv\Scripts\python.exe scripts\smoke_vision.py
cd e2e; pnpm exec playwright test vision.spec.ts console.spec.ts
backend\.venv\Scripts\python.exe scripts\benchmark.py --label reviewer --seconds 60
```

**Awaiting Phase 3 instruction.**
