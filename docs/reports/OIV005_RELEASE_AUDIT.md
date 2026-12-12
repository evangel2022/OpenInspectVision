# OIV-005 · 0.1.0 Source Release Candidate — Audit & Delivery Report

| | |
|---|---|
| Project | OpenInspect Vision |
| Version | **0.1.0** — source release candidate |
| Working directory | `E:\AI-Robot\OpenInspectVision` |
| Phase type | Release preparation (no new features) |
| Date | 2026-12-12 (Asia/Shanghai) |
| Release tree | `artifacts/release/OpenInspectVision-0.1.0-rc/` (**215 files, 8.54 MB**) |
| Verdict | **PASS_WITH_RESERVATIONS** — all P0 acceptance items pass; the release candidate is distributable as source. One recorded reservation (the demo/verification video is rendered at first run rather than shipped) does not affect source distribution. |

---

## 1. P0-1 — COCO demo image licensing (R-02)

### What was investigated

The six demo stills were COCO **val2017** photographs
(`000000000139/285/632/724/776/785.jpg`). Their provenance was traced to the
COCO terms of use:

> **cocodataset.org/dataset/termsofuse.htm** — *"The COCO Consortium does not own
> the copyright of the images. Use of the images must abide by the Flickr Terms
> of Use. The users of the images accept full responsibility for the use of the
> dataset, including but not limited to the use of any copies of copyrighted
> images that they may create from the dataset."*

Only the **annotations** carry CC BY 4.0. Per-image Flickr licence metadata was
not available for the six files, so no redistribution licence could be
evidenced. **No claim was made** that they were Apache-2.0 or otherwise licensed.

### Action taken

The images were **removed from the release package** and archived locally
(`artifacts/removed-coco-samples/`, git-ignored, never shipped). Their SHA-256
values were recorded before removal:

| File | SHA-256 |
|---|---|
| `000000000139.jpg` | `ffe0f0cec3b2e27aab1967229cdf0a0d7751dcdd5800322f0b8ac0dffb3b8a8d` |
| `000000000285.jpg` | `f3a2974ce3686332609124c70e3e6a2e3aca43fccf1cd1bd7c5c03820977f57d` |
| `000000000632.jpg` | `a4cd7f45ac1ce27eaafb254b23af7c0b18a064be08870ceaaf03b2147f2ce550` |
| `000000000724.jpg` | `5c0e559c75d3969c8e3e297b61f61063f78045c9d4802b526ba616361f3823fd` |
| `000000000776.jpg` | `1dd31e9059c491992be2f562624eb4093e17aee08b4f7baf5ff9ea24543b0a33` |
| `000000000785.jpg` | `83981537a7baeafbeb9c8cb67b3484dc26433f574b3685d021fa537e277e4726` |

### Replacement: synthetic, MIT-licensed scenes

`scripts/make_synthetic_assets.py` renders a warehouse-like scene from NumPy and
OpenCV drawing primitives (perspective floor, shelving with books, pallet,
worker with hi-vis vest, cones, potted plant, chair, laptop) with shading, haze,
vignette and film grain. It is original content, licensed MIT with the project.

* `assets/vision/samples_synthetic/demo-scene-{wide,left,right}.png`
* `assets/vision/samples_synthetic/LICENSE.json`
* the demo clip is rendered by the same script (`--video`)

**Verified against the real detector**: the synthetic scene produces genuine
inference results — e.g. 10 × `book` detections at up to **0.82** confidence.

All code, tests, scripts and documents were repointed to the synthetic assets
(13 files updated in the first pass plus 5 in the second); `assets/vision/samples/`
now contains only a `README.md` explaining the removal.

---

## 2. P0-2 — GPL codec boundary (R-01)

Full analysis: **[`docs/GPL_BOUNDARY.md`](../GPL_BOUNDARY.md)**. Automated evidence:
`scripts/verify_gpl_boundary.py` → `artifacts/phase5/gpl-boundary.json`.

### Import path and switches

| Item | State |
|---|---|
| `av` (PyAV 19.0.2) | Vendored FFmpeg built `--enable-version3 --enable-libx264 --enable-libx265`; `libx264`/`libx265` are **GPL-2.0-or-later** |
| OpenCV FFmpeg (`cv2` wheel) | **LGPL** build — used for all decoding, no GPL |
| `vision/h264.py` | **no** `av` import at module level; `probe_h264()` returns `False` unless `OIV_ALLOW_GPL_CODECS` is set |
| `OIV_STREAM_CODEC` | default `jpeg` |
| `OIV_ALLOW_GPL_CODECS` | default **unset** |
| `VisionRuntime.stream_prefer_h264` | `(codec == "h264") and probe_h264()` → **False** by default |

### Verification results (14/14 RC run, check 13)

```
import openinspect.vision.h264    -> av in sys.modules: False
import openinspect.vision.pipeline -> av in sys.modules: False
import openinspect.app            -> av in sys.modules: False
gpl_acknowledged()                -> False
probe_h264()                      -> False
av imported by the probe          -> False
```

Also enforced by `backend/tests/test_phase4_licensing.py` (5 tests).

### Distribution boundaries (recorded in `docs/GPL_BOUNDARY.md` §5)

| Form | GPL exposure | Obligation |
|---|---|---|
| **A. Source release (this candidate)** | **none in the shipped files** — no wheels, no FFmpeg, no PyAV binaries, no weights | MIT licence + third-party notices for anything redistributed |
| **B. User installs dependencies** | binaries land on the *user's* machine via PyPI | between the user and the GPL; the project neither ships nor relicenses them |
| **C. Future binary bundling** | **triggers GPL for the bundle** | provide corresponding source of GPL parts, ship GPL/FFmpeg/x264 texts (PyAV ships none), add no restrictions — **recommended: do not bundle** |

**No unaudited GPL binary is shipped**: the release tree contains no `.dll`,
`.so`, wheel, model weight or FFmpeg artefact (verified by the release scan).

---

## 3. P0-3 — Release content security audit

`scripts/release_scan.py` scans the whole payload for credentials, machine paths,
runtime state and caches:

| Pattern family | Result |
|---|---|
| AWS keys / GitHub tokens / `sk-…` / Slack tokens / JWT / private-key blocks / password assignments | **0 hits** |
| High-entropy token candidates | **0** |
| Windows user-profile paths, POSIX home-directory paths, and the local user name | **1 hit found and fixed** (see below) |
| Databases, WAL/SHM, logs, backups, uploads | **excluded** by the release builder |
| `.env`, `.pem`, `.key`, credentials files | **none present** |

**Issue found → fixed:** `docs/reports/ENVIRONMENT_AUDIT.md` contained the local
absolute interpreter paths (which include the operator's user name). They were
replaced with `<user-profile>` placeholders before publishing. No real secret
was found anywhere in the tree.

Release tree scan result (`scripts/release_scan.py`):

```
scanned 209 files — secret/path findings: 0 · forbidden files: 0 · RESULT: clean
```

The scan was extended with a self-exemption so the scanner does not flag its own
pattern list.

---

## 4. P0 — Source release package contents

`scripts/build_release.py` assembles the candidate and refuses to publish if the
result contains excluded patterns, model weights or scanner findings.

**Included (215 files, 8.54 MB):** `LICENSE` · `README.md` · `README.zh-CN.md` ·
`THIRD_PARTY_LICENSES.md` · `MODEL_LICENSES.md` · `CONTRIBUTING.md` ·
`ROADMAP.md` · `.github/ISSUE_TEMPLATE/*` · `backend/` (source, tests,
`requirements.txt`, `requirements.lock.txt`, `pyproject.toml`,
`models/README.md`) · `frontend/` (source, configs, lockfile) · `e2e/` ·
`scripts/` · `docs/` (API, PERSISTENCE, GPL_BOUNDARY, reports, 20 screenshots) ·
`assets/vision/samples_synthetic/`.

**Excluded:** `backend/data/**` (database, WAL, logs, uploads, backups) ·
`backend/models/*.onnx` · `frontend/dist/`, `node_modules/`, `.venv/`,
`__pycache__/`, `*.tsbuildinfo` · `artifacts/` · `assets/generated/*.mp4` ·
the removed COCO stills · every `.env`/secret file.

Documentation checklist status:

| Item | Status |
|---|---|
| MIT LICENSE + copyright | ✅ `LICENSE` |
| Chinese + English README | ✅ |
| THIRD_PARTY_LICENSES.md | ✅ (rewritten in Phase 4/5) |
| MODEL_LICENSES.md | ✅ |
| API.md | ✅ |
| PERSISTENCE.md | ✅ |
| Install / start / stop instructions | ✅ README §Quick start, `scripts/start.ps1 -Check` |
| Model download + SHA-256 verification | ✅ `backend/models/README.md`, `scripts/fetch_models.py` |
| Database backup and restore | ✅ README §Backup and restore, `docs/PERSISTENCE.md` §8 |
| System requirements and hardware compatibility | ✅ README §Requirements |
| Known limitations and risks | ✅ README §Not implemented yet, `ROADMAP.md`, this report §8 |

---

## 5. P0 — Clean-environment validation (14 items)

Run by `scripts/verify_release_rc.ps1` **against the release tree**
`artifacts/release/OpenInspectVision-0.1.0-rc`, in an isolated venv
(`artifacts/rc-work/venv`), isolated data directory (`artifacts/rc-work/data`)
and isolated port **8200**. Logs: `artifacts/phase5/clean-env-validation.log`,
machine-readable result: `artifacts/phase5/clean-env-validation.json`.

| # | Check | Result |
|---|---|---|
| 1 | Initialise from the release directory | **PASS** — 215 files, isolated data dir created |
| 2 | Install dependencies | **PASS** — fresh venv, 44 packages from the release `requirements.txt` |
| 3 | Start the service | **PASS** — ready in ~1 s |
| 4 | Health status | **PASS** — diagnostics `ok`, 8/8 checks green |
| 5 | Load SSD MobileNetV1 | **PASS** — `ssd-mobilenet-v1-coco` on CPU in ~1.3 s; registry verifies integrity + licence |
| 6 | Image CPU inference | **PASS** — measured ~10–22 ms (varies with machine load) |
| 7 | Video CPU inference | **PASS** — 40–55 frames processed continuously |
| 8 | WebSocket live stream | **PASS** — 10 frame messages received by a raw RFC6455 client |
| 9 | Create task + produce events | **PASS** — `INS-0001` completed with persisted events |
| 10 | Restart persistence | **PASS** — task, run summary and events survived; no phantom session |
| 11 | CSV / JSON export | **PASS** — both exports match the database record |
| 12 | Database backup + restore | **PASS** — backup verified; restore refused while the service holds the DB (409 `restore_service_running`); restored offline with a safety copy |
| 13 | Default JPEG mode: PyAV not loaded | **PASS** — see §2 |
| 14 | Shutdown + resource release | **PASS** — process exited, port released |

**Verdict: 14 / 14 PASS.**

> **Reservation R5-1:** the demo clip is **not** shipped (`assets/generated/` is
> git-ignored because it is derived media). The validator renders it from the
> release tree's own generator before step 7. A user running the product would do
> the same (`python scripts/make_synthetic_assets.py --video`) or import their own
> video. This is by design, but it means a fresh checkout has no ready-made video
> until it is rendered.

---

## 6. Phase 1–4 regression

Run against the development tree after every Phase 5 change.

| Suite | Result |
|---|---|
| Backend (`pytest`) | **127 passed** |
| Frontend unit (`vitest`) | 4 passed |
| TypeScript (`tsc -b`) | clean |
| Production build (`vite build`) | success |
| E2E console / vision / business / operations | **25 passed** |
| E2E screenshots | 7 passed |
| Offline contract | passed (Phase 4 script; assets unaffected) |

Note: three vision tests were briefly skipped when `conftest.py` still pointed at
the removed COCO folder; the fixture was repointed to the synthetic set and the
suite is green again.

---

## 7. P1 — Open-source presentation

| Item | Delivered |
|---|---|
| Product positioning | README opening + `ROADMAP.md` |
| Core features & architecture | README §What works today, architecture diagram (Phase 4 update adds `ModelRegistry`, `BackupManager`, health checks, structured logs) |
| Screenshots (Overview, Live Vision, Inspection, Events, Models, Reports) | `docs/screenshots/01–20` — all captured from the real UI |
| Real run-through demo | README §Run steps 1–6 (import → start → task → events → models → reports) |
| Real inference vs simulated data | README honesty contract + `docs/PERSISTENCE.md` §7 (provenance rules) |
| CPU-first capability | README §Vision engine; measured on the reference machine |
| GPU support status | README §Not implemented: **unavailable** — the installed ONNX Runtime exposes only the CPU provider; no CUDA runtime present |
| Roadmap | `ROADMAP.md` |
| Known limitations | README §Not implemented yet + `ROADMAP.md` |
| Contributing guide | `CONTRIBUTING.md` |
| Issue templates | `.github/ISSUE_TEMPLATE/{bug_report,feature_request}.md` |

No fabricated metrics or robot-hardware integration is presented anywhere.

---

## 8. Version definition

**OpenInspect Vision 0.1.0** — local · simulation-first (for demo assets) ·
edge-first · CPU ONNX inference · image and video input · live visualisation ·
persisted inspection tasks and events · CSV/JSON report export.

**Not delivered in 0.1.0** (stated in the README and ROADMAP): GPU inference,
ROS integration, real robot control, binary installer, HTML/PDF reports,
live camera/RTSP, multi-user auth.

---

## 9. Acceptance criteria (§七)

| Criterion | Status |
|---|---|
| 6 COCO images licensed or removed | ✅ **removed**, archived locally, replacements are MIT synthetic scenes |
| Default mode does not load PyAV | ✅ verified in the release tree (check 13) |
| GPL optional-feature boundary fully documented | ✅ `docs/GPL_BOUNDARY.md` incl. per-distribution-form obligations |
| Release directory free of databases, secrets, user data, caches | ✅ 209 files scanned, 0 findings; builder excludes them by pattern |
| Chinese and English documentation complete | ✅ |
| 14 independent-environment checks pass | ✅ **14/14** |
| Phase 1–4 core regression passes | ✅ 127 backend + 25 E2E + 7 screenshot tests |
| Model source, licence and hash recorded | ✅ `MODEL_LICENSES.md`, `backend/models/README.md` |
| Release candidate installs and starts repeatedly in a clean environment | ✅ fresh venv install + start verified twice (initial run and re-run) |

---

## 10. Risks and open items

| ID | Risk / open item | Impact | Mitigation / status |
|---|---|---|---|
| **R5-1** | The demo clip is generated, not shipped. | A fresh clone has no video until rendered. | Documented in README and this report; rendering takes a few seconds. |
| **R5-2** | `av` remains declared in `requirements.txt`, so a user installing dependencies receives the GPL-bundled wheel. | No licence problem for the **source** distribution; becomes one only if the user redistributes a bundle. | Documented in `docs/GPL_BOUNDARY.md` §5; default runtime never loads it. |
| **R5-3** | The PyAV wheel ships no GPL/FFmpeg licence texts (G-1). | Only matters for binary bundling. | Recorded as U-02 in `THIRD_PARTY_LICENSES.md`. |
| **R5-4** | GPU path is unaudited and unavailable (U-10). | No GPU acceleration. | Stated in README/ROADMAP; CPU meets all targets. |
| **R5-5** | `jinja2`/`reportlab` are declared but unused (U-05/U-06). | Slight dependency bloat. | Recorded; removing them changes the pinned environment and is deferred. |
| **R5-6** | Restore requires stopping the service (the running process holds the WAL). | Operational step. | The API returns 409 `restore_service_running` with an explicit message; the RC validator performs the offline restore and confirms it works. |
| **R5-7** | The demo/verification assets are vector-style renderings, so typical detections are limited classes (e.g. `book`). | The demo shows fewer object classes than a photo would. | Acceptable: the point is a licence-clean, real-inference demo. Users import their own media for richer output. |
| **R5-8** | Synthetic scenes are 4–5 MB PNGs (1.25 MB each). | Repository size. | Acceptable; assets are small and regenerable. |

**No secret leakage, no unrecoverable data state, no licence uncertainty in the
default runtime, and no core functionality regression was found.**

---

## 11. Deliverables produced

| Deliverable | Location |
|---|---|
| Source release candidate | `artifacts/release/OpenInspectVision-0.1.0-rc/` (215 files, 8.54 MB) |
| Release manifest | `artifacts/phase5/release-manifest.json` |
| This audit report | `docs/reports/OIV005_RELEASE_AUDIT.md` |
| Clean-environment validation report | `docs/reports/OIV005_CLEAN_ENV_VALIDATION.md` |
| GPL boundary document | `docs/GPL_BOUNDARY.md` |
| Third-party licences (updated) | `THIRD_PARTY_LICENSES.md` |
| Model + asset licence list (updated) | `MODEL_LICENSES.md`, `assets/vision/samples_synthetic/LICENSE.json` |
| EN/ZH READMEs (updated asset paths) | `README.md`, `README.zh-CN.md` |
| Synthetic asset generator | `scripts/make_synthetic_assets.py` |
| Release tooling | `scripts/build_release.py`, `scripts/release_scan.py`, `scripts/verify_gpl_boundary.py`, `scripts/verify_release_rc.ps1` |
| Community files | `CONTRIBUTING.md`, `ROADMAP.md`, `.github/ISSUE_TEMPLATE/*` |
| Screenshots | `docs/screenshots/01–20` |

---

## 12. Verdict

**PASS_WITH_RESERVATIONS** — the 0.1.0 source release candidate satisfies every
P0 acceptance criterion: the licence-uncertain COCO imagery is out of the package
and replaced with original MIT content, the GPL codec boundary is enforced in code
and evidenced by automated checks, the payload is free of secrets, machine paths,
databases and caches, documentation is complete in both languages, the 14-point
independent-environment validation passes, and the Phase 1–4 regression is green.
The single reservation (the demo clip is rendered rather than shipped) is by
design and documented.

**No Git operation has been performed. No release has been published.**

Awaiting explicit authorisation before any `git init`/`commit`/`tag`/push or
GitHub release.
