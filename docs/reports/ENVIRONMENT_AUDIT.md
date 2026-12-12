# OpenInspect Vision — Phase 0 Environment Audit

> Status: **Phase 0 audit complete** · Date: 2026-12-11 (Asia/Shanghai) · Auditor: DSH agent (root, `lead`)
> Scope: `E:\AI-Robot\OpenInspectVision` only. No system configuration was modified.

## 1. Working directory check

| Check | Result |
|---|---|
| Fixed working directory `E:\AI-Robot\OpenInspectVision` | Exists, **empty** before initialization (0 files, 0 directories) |
| Pre-existing user files at risk of overwrite | **None found** — no deletion or overwrite of user data occurred |
| Parent directory `E:\AI-Robot` | Contains only `OpenInspectVision` |
| Free disk space on `E:` | ≈ 208 GiB free |
| Operations outside the project directory | None (read-only inspection of toolchains) |

## 2. Hardware

| Component | Value |
|---|---|
| OS | Windows 10.0.26300 (Windows 11 family) |
| CPU | Intel Core i5-14600KF — 14 cores / 20 logical threads |
| RAM | 31.8 GB |
| GPU | NVIDIA GeForce RTX 5050, 8151 MiB VRAM, driver 621.14 (`nvidia-smi` reports GPU utilisation + temperature → usable for telemetry) |
| `nvidia-smi` | Available on PATH; NVML 621.14 |

## 3. Toolchain availability

| Tool | Found | Version / Path | Notes |
|---|---|---|---|
| Python 3.14.4 | yes | `<user-profile>\AppData\Local\Programs\Python\Python314\python.exe` | Default on PATH. **Ecosystem risk** (see §4) — not used for the project venv |
| Python 3.12.13 | yes | `<user-profile>\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe` | **Chosen runtime** for the backend venv (see §4) |
| Python 3.13 | registered but broken | `py -0p` entry fails with "Unable to create process" | Ignored |
| Node.js | yes | `C:\Program Files\nodejs\node.exe` v26.13.0 | OK |
| npm | yes | 11.20.0 | npm registry configured as `https://registry.npmmirror.com` (fast, reachable) |
| pnpm | yes | 12.9.1 (global script) | Used for the frontend workspace; requires explicit `--allow-build=esbuild` for the esbuild postinstall (pnpm 10+ build-script policy) |
| Git | yes | 2.56.0 | **Not used** — commit/push are out of scope for this task |
| MSVC C++ build tools | yes | Visual Studio Build Tools 18.12 (vswhere reports complete, `vcvars64.bat` present) | Enables a future pybind11 C++ data-plane module |
| CMake / cl / g++ on PATH | **not on PATH** | MSVC available only via `vcvars64.bat`; CMake absent | C++ work is deferred by design (§ note) |
| FFmpeg | **not installed** | — | Video decode will use **OpenCV's bundled FFmpeg** (opencv-python-headless wheels ship their own ffmpeg DLL). Standalone FFmpeg binary is optional: the OS/WebCodecs path is the fallback. No system-level install performed. |
| `uv` | not on PATH | uv-managed CPython present | Not required |

## 4. Environment decisions and risks

### 4.1 Python runtime: 3.12 (not the system default 3.14)
The system default Python is 3.14.4. Every wheel probed against PyPI for the vision stack required an
explicit check; parts of the ML ecosystem (e.g. some `onnxruntime`/`opencv` builds, native wheels) lag
behind new CPython releases. A uv-managed **CPython 3.12.13** is already present and all required wheels
exist as `cp312 win_amd64` builds. The backend therefore runs in an **isolated venv**
`backend\.venv` created from that interpreter. Nothing global was modified.

### 4.2 Network / package installs
- `pypi.org` index is reachable but **`files.pythonhosted.org` downloads stall** on this link
  (a single 12.6 MB numpy wheel exceeded 5 min). Root cause verified by timing `curl` against the CDN.
- Workaround: installs were performed through the Aliyun PyPI mirror
  (`https://mirrors.aliyun.com/pypi/simple/`, measured ≈ 4.7 MB/s). Packages were resolved from that
  mirror; full pinned output is in `backend/requirements.lock.txt`.
- npm mirror `registry.npmmirror.com` works; a project-scoped `frontend/.npmrc` pins it (no global config
  change).
- **Consequence for a third-party developer:** `README` documents both mirrors, but the product itself
  has **zero network dependencies at runtime** (offline-first requirement).

### 4.3 GPU / inference backends
- NVIDIA RTX 5050 is present. `onnxruntime==1.22.1` (CPU wheel) exposes only
  `AzureExecutionProvider`, `CPUExecutionProvider`.
- `onnxruntime-gpu` on Windows is **CUDA-build dependent**: versions ≥ 1.24 require CUDA 12.x runtime DLLs
  from the `nvidia-*` pip packages; versions ≤ 1.23 require a CUDA 11/12 toolkit installation. **No CUDA
  toolkit is installed** on this machine.
- Decision (to be executed in **Phase 2**, not now): attempt an *isolated, venv-local* `onnxruntime-gpu`
  install (pip CUDA redistributables, no system change). If it fails, CPU inference is the supported path
  and CUDA is reported as unavailable — **never faked**. The backend abstraction (`InferenceBackend`)
  keeps CUDA/TensorRT/OpenVINO as pluggable, optional providers.

### 4.4 C++ data plane
MSVC is available but CMake is not on PATH. Per OIV-001 §3 ("do not over-develop C++"), 0.1.0 ships a
Python + OpenCV + ONNX Runtime pipeline first. The pybind11 interface boundary will be documented in
Phase 2 and implemented only where a measured benefit exists.

## 5. Isolated development environment created

| Item | Value |
|---|---|
| Backend venv | `E:\AI-Robot\OpenInspectVision\backend\.venv` (Python 3.12.13) |
| Backend packages | fastapi 0.167.0, uvicorn 0.56.0, pydantic 2.14.4, pydantic-settings 2.16.4, python-multipart 0.0.34, numpy 2.2.6, opencv-python-headless 4.12.0.88, pillow 13.0.0, onnxruntime 1.22.1, psutil 7.2.2, jinja2 3.1.6, reportlab 5.1.3, pytest 9.2.0, pytest-asyncio 1.5.0, httpx 0.29.0 |
| Backend verification | `cv2 4.12.0`, `numpy 2.2.6`, `onnxruntime 1.22.1 (CPU)`, `fastapi 0.167.0` all import successfully |
| Frontend | pnpm workspace, React 19.3.1, Vite 6.4.6, TypeScript 5.8.3, Tailwind CSS 4.3.5, Recharts 2.15.4, react-router-dom 7.18.7, lucide-react 0.525.0, Vitest 3.2.7 |
| Gaps carried forward | FFmpeg binary absent (OpenCV-internal decoder used), CUDA runtime absent (CPU EP), CMake absent (C++ deferred) |

## 6. Phase 0 exit criteria

- [x] Fixed working directory checked, confirmed free of pre-existing user files.
- [x] Project skeleton established (frontend / backend / docs / scripts).
- [x] Isolated environments created and verified (Python venv, Node workspace).
- [x] Python / Node / C++ toolchain availability determined.
- [x] Blockers and gaps made explicit (this document) — none block Phase 1.
