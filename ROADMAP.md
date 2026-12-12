# Roadmap

OpenInspect Vision **0.1.0** is a source release candidate: a local, offline,
CPU-first vision inspection workstation. This roadmap describes direction, not
commitments; nothing here is shipped unless the matching milestone says so.

## Shipped

| Milestone | Delivered |
|---|---|
| **Phase 1 — Product skeleton** | Six-page industrial console, typed API contract, edge service, offline transport fallback |
| **Phase 2 — Vision engine** | Image/video import, bounded-queue pipeline, ONNX Runtime CPU inference (SSD MobileNetV1), WebSocket frame stream, Live Vision workstation |
| **Phase 3 — Persisted workflow** | SQLite (WAL, migrations) for tasks, runs, events, model records; inspection state machine; report export (CSV/JSON) |
| **Phase 4 — Runtime hardening** | Idempotent stop, input pre-flight, model integrity registry, health checks, structured rotating logs, backup/restore, one-command start |
| **Phase 5 — Release candidate** | Licence-clean assets, GPL boundary enforcement, release tree, clean-environment validation |

## Next (candidate work, not scheduled)

### Near term
- **HTML and PDF report export** (0.1.x ships CSV/JSON only).
- **Cleaner dependency set** — remove the unused `jinja2`/`reportlab` declarations
  and split runtime from test dependencies (recorded as U-05/U-06).
- **Operator identity** — a local display name on task/event actions instead of
  the fixed `local` operator.
- **Inspection rules** — configurable per-class thresholds and severity mapping
  instead of the built-in policy.

### Mid term
- **GPU execution provider (optional)** — `onnxruntime-gpu` + CUDA EP, with the
  same licence review and a documented fallback to CPU. Requires a CUDA runtime
  and its own licensing audit; CPU remains the supported default.
- **Additional detection models** — any SSD/SSDLite ONNX export with matching
  preprocessing can be registered today; classification models would need a new
  adapter.
- **Synthetic scene library** — more generated scenes and classes so demos and
  tests never need third-party imagery.

### Longer term / explicitly out of scope for 0.1.x
- **ROS / robot integration** and **motion control** — not planned for this
  product line; the workstation is deliberately ROS-free.
- **Live camera / RTSP ingestion** — file-based sources only in 0.1.x.
- **Multi-user authentication and roles** — the service is loopback-only and
  single-operator.
- **Binary installers** — shipping a packaged build would trigger GPL obligations
  for the bundled codec libraries (see `docs/GPL_BOUNDARY.md` §5). Source
  distribution is the supported form.
- **Cloud synchronisation** — contradicts the offline-first design.

## How items are chosen

Work is driven by real use on edge hardware: if something must be measured to be
claimed, it is benchmarked before it is described. Feature requests that require
fabricated demo data are out of scope.
