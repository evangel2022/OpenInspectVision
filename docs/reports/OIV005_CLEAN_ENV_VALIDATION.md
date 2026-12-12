# OIV-005 · Clean-Environment Validation Report (0.1.0 source release candidate)

> Companion to `OIV005_RELEASE_AUDIT.md`. Every result below comes from a run of
> `scripts/verify_release_rc.ps1` **against the release tree**, not against the
> development checkout. Raw evidence is listed at the end.

## 1. What was validated

| | |
|---|---|
| Subject | `artifacts/release/OpenInspectVision-0.1.0-rc/` (213 files, built by `scripts/build_release.py`) |
| Isolated Python | fresh venv at `artifacts/rc-work/venv` (Python 3.12.13), dependencies installed **only** from the release tree's `backend/requirements.txt` |
| Isolated data | `artifacts/rc-work/data` — brand-new empty directory and database |
| Isolated port | **8200** (the development service on 8000 was not used) |
| Model | `backend/models/ssd_mobilenet_v1.onnx` of the host (weights are not shipped; SHA-256 verified by the registry) |
| Validator | `scripts/verify_release_rc.ps1` + `scripts/clean_env_check.py` |

The development database (`backend/data/openinspect.db`) was **not** touched by
this run: the validator points `OIV_DATA_DIR` at its own directory before starting
the service.

## 2. Results — 14/14 PASS

| # | Check | Result | Detail |
|---|---|---|---|
| 1 | Initialise from the release directory | **PASS** | 213 files present; isolated data directory created |
| 2 | Install dependencies | **PASS** | fresh venv, 44 packages installed from the release requirements |
| 3 | Start the service | **PASS** | ready ~1 s after launch |
| 4 | Health status | **PASS** | `/system/diagnostics` = `ok`; 8/8 startup checks green |
| 5 | Load SSD MobileNetV1 | **PASS** | `ssd-mobilenet-v1-coco` loaded on `cpu` in ~1.3 s; registry reports integrity + licence verified |
| 6 | Image CPU inference | **PASS** | measured ~10–22 ms per frame (machine-load dependent) |
| 7 | Video CPU inference | **PASS** | 40–55 frames processed continuously (clip rendered from the synthetic scene by the release tree's own generator) |
| 8 | WebSocket live stream | **PASS** | 10 `frame` messages received by a raw RFC6455 client |
| 9 | Create task + produce events | **PASS** | task `INS-0001` completed, real detection events persisted with `provenance=model_inference` |
| 10 | Restart persistence | **PASS** | after a full process restart: task, run summary (frames + P95) and events all still present; engine session idle (no phantom run) |
| 11 | CSV / JSON export | **PASS** | both exports generated and matched against the database record |
| 12 | Database backup + restore | **PASS** | backup created and verified; restore **without confirmation** refused (`restore_not_confirmed`); restore **while running** refused with 409 `restore_service_running`; after stopping the service the restore completed and kept a safety copy |
| 13 | Default JPEG mode: PyAV not loaded | **PASS** | `av` absent from `sys.modules` for `openinspect.vision.h264`, `...pipeline`, `...app`; `gpl_acknowledged()` False; `probe_h264()` False |
| 14 | Shutdown + resource release | **PASS** | process exited, port 8200 released, no orphan listeners |

**Verdict: PASS — 14/14.**

## 3. Defects found by this validation and fixed

The clean-environment run was genuinely useful: it surfaced three real defects
that the development environment had masked.

| # | Defect | Root cause | Fix |
|---|---|---|---|
| 1 | `POST /backups/restore` returned **500** instead of a clear error | `restore_backup()` prepended the backup directory to an absolute path (`backups\…\backups\…`), and a WAL lock surfaced as an unhandled `PermissionError` | Accept both bare file names and paths; map lock failures to `BackupError(code="restore_service_running")` → HTTP **409** with an actionable message |
| 2 | Demo video missing in the release tree | `assets/generated/` is git-ignored (derived media), so a clean copy has no clip | `clean_env_check.py` renders it with the release tree's own `scripts/make_synthetic_assets.py --video` before the video check |
| 3 | Safety-copy name produced a double extension (`…db.bak` → `…db`+`.bak`) | `Path.with_name()` composed from `stem` **and** `suffix` | Use `stem` only |

Each fix is covered by the existing backup test-suite (`test_phase4_backup.py`,
10 tests) and re-verified by the validator run above.

## 4. How to reproduce

```powershell
# from the project root
powershell -ExecutionPolicy Bypass -File scripts\verify_release_rc.ps1

# rebuild the release tree first (after changing any source file)
backend\.venv\Scripts\python.exe scripts\build_release.py --force
```

The script stops the isolated service it started, never touches the development
service, and writes its evidence under `artifacts/phase5/`.

## 5. Evidence files

| File | Content |
|---|---|
| `artifacts/phase5/clean-env-validation.log` | full timestamped log of all 14 checks |
| `artifacts/phase5/clean-env-validation.json` | machine-readable pass/fail per check |
| `artifacts/phase5/rc-results.json` | functional detail (inference ms, frames, events, task ids) |
| `artifacts/phase5/gpl-boundary.json` | PyAV import-graph evidence |
| `artifacts/phase5/release-manifest.json` | files included/excluded from the release tree and the scan result |
| `artifacts/phase5/rc-service.{out,err}.log` | service stdout/stderr of the isolated instance |

## 6. Notes and limitations

* The validation renders the demo clip from source because derived media is not
  distributed (see reservation R5-1 in the audit report).
* Inference latency in checks 6–7 varies with background load on the machine; the
  numbers above are those recorded in the run log, not a performance guarantee
  (the 30-minute performance regression is in `docs/reports/PERFORMANCE_REPORT.md`).
* Model weights come from the host because they are fetched at install time by
  `scripts/fetch_models.py`; the validation confirms the registry verifies their
  SHA-256 and licence before they are used.
