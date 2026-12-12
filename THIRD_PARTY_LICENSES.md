# Third-Party Licenses — OpenInspect Vision 0.1.0

> **RELEASE CANDIDATE 0.1.0 — summary.** This inventory covers exactly what the
> source release ships: Python/TypeScript source, documentation and MIT-licensed
> synthetic demo scenes. It contains **no third-party binaries, no FFmpeg, no
> model weights and no third-party imagery**. The only GPL components in the
> dependency *ecosystem* are the libx264/libx265 libraries bundled inside the PyAV
> wheel; they are gated behind an explicit opt-in and never load by default — see
> `docs/GPL_BOUNDARY.md`. OpenCV's bundled FFmpeg is LGPL. No AGPL/GPL code runs on
> the default runtime path.

Complete inventory of **every component that reaches a 0.1.x release candidate**, split by how it is
distributed. This revision is the evidence-based re-audit required by
[PHASE4_AUDIT.md](docs/reports/PHASE4_AUDIT.md) §5 (R-09) and OIV-001 §5 ("must separately verify
code, model weights, training data and third-party dependency licenses").

**Scope and method.** Every row below was verified against the installed artifact on this machine,
not copied from memory or from the project's own claims:

| Source of truth | What it proves |
|---|---|
| `backend/.venv/Scripts/python.exe -m pip list` (49 distributions) | actual installed Python versions |
| `backend/.venv/Lib/site-packages/<pkg>-<ver>.dist-info/METADATA` → `License`, `License-Expression`, `Classifier: License::` | the license the *installing* artifact declares |
| `<dist-info>/licenses/*`, `<pkg>/LICENSE*`, `<pkg>/ThirdPartyNotices.txt` | the license text actually shipped inside the wheel |
| `pnpm licenses list [--prod|--dev]` in `frontend/` and `e2e/` | JS/TS production and development license sets |
| `cv2.getBuildInformation()`, `av.library_versions`, raw string scan of the vendored `.dll` files | native build configuration (FFmpeg feature set, linked codecs) |

Machine-readable pins: `backend/requirements.txt`, `backend/requirements.lock.txt`,
`frontend/pnpm-lock.yaml` (lockfileVersion 9.0), `e2e/pnpm-lock.yaml` (9.0).
Model weights: [MODEL_LICENSES.md](MODEL_LICENSES.md). Product license: [LICENSE](LICENSE) (MIT).

> **Distribution model assumed by this document.** 0.1.x is distributed as **source code only**
> (GitHub). Python and JavaScript dependencies are installed by the user from public registries
> (`pip install -r requirements.txt` against PyPI, `pnpm install` against the locked registry), and
> the model weights are fetched at install time by `scripts/fetch_models.py` (SHA-256 verified).
> **No pre-built binaries, wheels, installers or container images are redistributed by this
> project.** §5.5 explains why this distinction decides which obligations apply — and which ones
> would appear the moment a binary bundle is published.

---

## 1. Runtime dependencies — Python backend (`backend/requirements.txt`, direct)

These are the packages the backend imports and that run in every deployment. Versions are the ones
installed and verified; license is the value declared by that exact artifact.

| Package | Version | License (declared) | Evidence | Use in this product |
|---|---|---|---|---|
| fastapi | 0.167.0 | MIT | `License-Expression: MIT` | HTTP/WebSocket API layer |
| starlette | 1.10.0 | BSD-3-Clause | `License-Expression: BSD-3-Clause` | transitive ASGI framework under FastAPI |
| uvicorn | 0.56.0 | BSD-3-Clause | `License-Expression: BSD-3-Clause` | ASGI server |
| websockets | 17.4 | BSD-3-Clause | `License-Expression: BSD-3-Clause` | `/ws/vision` frame stream (via `uvicorn[standard]`) |
| httptools | 0.9.0 | MIT | `License-Expression: MIT` + vendored `http-parser`/`llhttp` (MIT) | uvicorn HTTP parser |
| pydantic | 2.14.4 | MIT | `License-Expression: MIT` | request/response models |
| pydantic-core | 2.50.5 | MIT | `License-Expression: MIT` | transitive (Rust core) |
| pydantic-settings | 2.16.4 | MIT | `License-Expression: MIT` | configuration |
| python-multipart | 0.0.34 | Apache-2.0 | `License-Expression: Apache-2.0` | upload form parsing |
| numpy | 2.2.6 | BSD-3-Clause | `License: Copyright (c) 2005-2024, NumPy Developers…`, `Classifier: … BSD License` | arrays / preprocessing / SSD decoding |
| opencv-python-headless | 4.12.0.88 | Apache-2.0 (bindings) | `License: Apache 2.0`, `Classifier: Apache Software License` — **but see §5.1** | decode, resize, colour, draw |
| pillow | 13.0.0 | MIT-CMU | `License-Expression: MIT-CMU`, `Classifier: … BSD License` | image I/O helpers |
| onnxruntime | 1.32.0 | MIT | `License: MIT License`, `Classifier: MIT` | inference (CPUExecutionProvider) |
| psutil | 7.2.2 | BSD-3-Clause | no `License-Expression`; `Classifier: … BSD License` + `LICENSE` shipped | CPU/RAM/GPU metrics |
| **av (PyAV)** | **19.0.2** | BSD-3-Clause (bindings) | `License-Expression: BSD-3-Clause` — **but see §5.2** | H.264 access-unit encoding for the live stream (optional) |

### 1.1 Declared but **unused** runtime dependencies (recommendation: remove before release)

| Package | Version | License | Verdict |
|---|---|---|---|
| jinja2 | 3.1.6 | BSD-3-Clause (`Classifier: BSD License`) | **Declared, never imported.** `grep -r "jinja2|Jinja|Template(" backend/openinspect` → no matches; no `.j2/.jinja/.html` templates exist under `backend/`. |
| reportlab | 5.1.3 | BSD (ReportLab's own BSD-style `LICENSE`) | **Declared, never imported.** `grep -r "reportlab|SimpleDocTemplate" backend/openinspect` → no matches. |

The Phase 3 report export is implemented with the **standard library only**:
`backend/openinspect/routers/business.py:504-559` builds JSON with `json.dumps` and CSV with
`csv.writer` (`report_to_csv` at line 605). PDF/HTML reports do not exist in this codebase. Both
packages are permissive, so this is **not a compliance risk** — it is dead weight in the dependency
graph (larger attack surface, more license text to ship) and each removal is a one-line change to
`requirements.txt`. Left untouched by this audit because code/dependency changes are out of scope.

### 1.2 Transitive runtime dependencies (installed by `pip`, not written by this project)

All verified from their own `METADATA`:

| Package | Version | License | Pulled in by |
|---|---|---|---|
| anyio | 4.16.0 | MIT | fastapi / starlette |
| idna | 3.22 | BSD-3-Clause | anyio |
| typing_extensions | 4.16.0 | PSF-2.0 | pydantic / starlette |
| typing-inspection | 0.4.5 | MIT | pydantic / fastapi |
| annotated-types | 0.8.0 | MIT | pydantic |
| annotated-doc | 0.0.7 | MIT | fastapi |
| opentelemetry-api | 1.46.1 | Apache-2.0 | fastapi |
| click | 8.5.1 | BSD-3-Clause | uvicorn |
| h11 | 0.16.0 | MIT | uvicorn |
| python-dotenv | 1.2.4 | BSD-3-Clause | `uvicorn[standard]` |
| PyYAML | 6.0.4 | MIT | `uvicorn[standard]` |
| watchfiles | 1.3.0 | MIT | `uvicorn[standard]` |
| colorama | 0.4.6 | BSD | `uvicorn[standard]`/pytest on Windows |
| **certifi** | 2026.11.20 | **MPL-2.0** | onnxruntime / httpx (CA bundle) |
| charset-normalizer | 3.5.3 | MIT | httpx |
| flatbuffers | 25.12.19 | Apache-2.0 | onnxruntime |
| protobuf | 7.37.0 | BSD-3-Clause | onnxruntime |
| sympy | 1.14.0 | BSD-3-Clause | onnxruntime (shape inference) |
| mpmath | 1.3.0 | BSD | sympy |
| coloredlogs | 15.0.1 | MIT | onnxruntime |
| humanfriendly | 10.1 | MIT | coloredlogs |
| packaging | 26.4 | `Apache-2.0 OR BSD-2-Clause` | sympy / pytest |

**`certifi` deserves one sentence:** MPL-2.0 is file-level (weak) copyleft. It is consumed
unmodified, dynamically, and is not linked into project code, so MPL-2.0 imposes no source
disclosure on this project — only that the MPL'd files stay MPL'd if redistributed. Keep its
`LICENSE` when bundling (§5).

---

## 2. Runtime dependencies — frontend (`frontend/package.json`, bundled into `frontend/dist`)

`pnpm licenses list --prod` in `frontend/`: **52 packages** (direct + transitive), distribution:

| License | Packages | Notable members |
|---|---|---|
| MIT | 34 | react 19.3.1, react-dom 19.3.1, react-router / react-router-dom 7.18.7, recharts 2.15.4, clsx 2.1.1, tailwind-merge 3.7.3, @babel/runtime 7.29.17, lodash 4.18.1, prop-types 15.8.1, react-smooth, recharts-scale, decimal.js-light, dom-helpers, eventemitter3, fast-equals, tiny-invariant, set-cookie-parser, cookie, js-tokens, loose-envify, object-assign, scheduler, csstype and the `@types/d3-*` type-only packages |
| ISC | 12 | lucide-react 0.525.0, d3-array, d3-color, d3-format, d3-interpolate, d3-path, d3-scale, d3-shape, d3-time, d3-time-format, d3-timer, internmap |
| BSD-3-Clause | 2 | d3-ease 3.0.2, react-transition-group 4.4.5 |
| Apache-2.0 | 1 | class-variance-authority 0.7.1 |
| OFL-1.1 | 2 | @fontsource-variable/inter 5.3.1, @fontsource-variable/jetbrains-mono 5.3.1 |
| MIT AND ISC | 1 | victory-vendor 36.9.2 (recharts' internal d3 re-export) |

Direct runtime dependencies and their roles:

| Package | Locked version | License | Use |
|---|---|---|---|
| react / react-dom | 19.3.1 | MIT | UI runtime |
| react-router-dom | 7.18.7 | MIT | client routing |
| recharts | 2.15.4 | MIT | metrics charts |
| lucide-react | 0.525.0 | **ISC** | icon set (SVG components inlined into the bundle) |
| clsx | 2.1.1 | MIT | class composition |
| tailwind-merge | 3.7.3 | MIT | class merging |
| class-variance-authority | 0.7.1 | Apache-2.0 | variants |
| @fontsource-variable/inter | 5.3.1 | **OFL-1.1** | UI font (self-hosted `woff2` in the bundle) |
| @fontsource-variable/jetbrains-mono | 5.3.1 | **OFL-1.1** | mono font (self-hosted `woff2`) |

**No** GPL/AGPL/SSPL/Commons-Clause package appears in the production set. The two non-code
licenses (ISC for icons, OFL-1.1 for fonts) do **not** affect the project's code license; OFL-1.1
grants commercial embedding/bundling of the font and only restricts selling the font *by itself*.
OFL-1.1 requires the copyright notice and license to be bundled with the font files — the
`@fontsource-variable/*` packages carry `LICENSE`; keep it in any binary bundle.

---

## 3. Optional dependencies (installed, but not exercised in the default configuration)

| Optional path | Component | Version | License (declared) | When it runs |
|---|---|---|---|---|
| H.264 live stream (`OIV_STREAM_CODEC=h264`) | av (PyAV) — *already a declared runtime dep*, see §5.2 | 19.0.2 | BSD-3-Clause bindings; **vendored FFmpeg + libx264/libx265 are GPL-2.0-or-later** | only when the env var is set |
| GPU inference (`OIV_BACKEND=cuda`, "GPU EP optional") | `onnxruntime-gpu` — **not installed, not declared** | n/a | MIT (same project) | user installs it themselves |
| Model upgrade | `backend/models/user_ssd.onnx` (operator-supplied weights) | n/a | operator's responsibility | when present |

The CUDA path is documented in [README.md](README.md) / `backend/openinspect/vision/providers.py`
(which reports CUDA as *unavailable* and instructs the operator to install `onnxruntime-gpu`). The
installed wheel exposes only `AzureExecutionProvider, CPUExecutionProvider`
(`onnxruntime.get_available_providers()`), so **no NVIDIA/TensorRT/CUDA binary is currently part of
the dependency graph**. If a binary bundle is ever produced with `onnxruntime-gpu`, NVIDIA's CUDA
EULA and cuDNN license terms must be reviewed separately — they are **not** open-source licenses.

---

## 4. Development / test dependencies (not shipped)

### 4.1 Python (present in `backend/.venv`, declared in `requirements.txt` §Tests)

Note: none of these is imported by `backend/openinspect/` (the product code); they are only used by
`backend/tests/` or not used at all. See U-06.

| Package | Version | License (declared) | Use |
|---|---|---|---|
| pytest | 9.2.0 | MIT | test runner |
| pytest-asyncio | 1.5.0 | Apache-2.0 | `requirements.txt:30` / installed; **not referenced by any test**: `grep -r pytest_asyncio backend/tests` → no match and `backend/pytest.ini` sets no `asyncio_mode` |
| httpx | 0.29.0 | BSD-3-Clause | TestClient transport |
| httpcore | 1.0.9 | BSD-3-Clause | transitive |
| iniconfig | 2.3.1 | MIT | transitive |
| pluggy | 1.7.0 | MIT | transitive |
| Pygments | 2.21.0 | BSD-2-Clause | transitive (pytest output) |
| pyreadline3 | 3.5.6 | BSD | Windows readline shim |
| **pip** | 26.3.1 | MIT | installer present inside `backend/.venv` (not a product dependency) |

> `requirements.txt` mixes tests into the same list as runtime packages (lines 28-31). This is why
> `backend/requirements.lock.txt` contains pytest/httpx/Pygments even though the backend never
> imports them. See §5 for how this affects the release archive.

### 4.2 Frontend / E2E (`pnpm licenses list --dev`)

`frontend/` dev set: **173 packages** — MIT 151, ISC 7, Apache-2.0 6, BSD-3-Clause 2,
BSD-2-Clause 2, MPL-2.0 2 (`lightningcss`, `lightningcss-win32-x64-msvc`), MIT-0 1,
BlueOak-1.0.0 1 (`graceful-fs`), **CC-BY-4.0 1 (`caniuse-lite` — a *data* license on a browser
compatibility database, contains no code of the project)**, plus the build chain
(vite 6.4.6, typescript 5.8.3, tailwindcss/@tailwindcss/* 4.3.5, vitest 3.2.7, jsdom 26.1.0,
@testing-library/*, @babel/*, rollup 4.70.2, esbuild 0.25.12, postcss 8.5.34).
`e2e/` set: **3 packages**, all Apache-2.0 (`@playwright/test` 1.65.2, `playwright`, `playwright-core`).

Neither dev set is distributed. Two footnotes: `caniuse-lite` (CC BY 4.0) requires attribution only
if its *data* is redistributed — it is build-time input, not bundled output; and the Playwright
browsers themselves are only downloaded on the developer's machine.

---

## 5. Native media components (FFmpeg / OpenCV / PyAV) — evidence-based findings

This is the section that the previous revision of this document deferred ("re-verify against the
wheel's bundled LICENSE files before publishing a binary bundle — R-09"). The verification has now
been performed. Nothing here is inferred from the package name or the license classifier.

### 5.1 OpenCV wheel — `opencv-python-headless==4.12.0.88`

**What is in the wheel** (`backend/.venv/Lib/site-packages/cv2/`):

| File | Size | Note |
|---|---|---|
| `cv2.pyd` | 70.8 MB | OpenCV 4.12.0 core, statically built (`Built as dynamic libs?: NO`) |
| `opencv_videoio_ffmpeg4120_64.dll` | 28.3 MB | the vendored FFmpeg build, loaded dynamically by `cv2.VideoCapture` |
| `LICENSE.txt` | 1.1 KB | **MIT** — this is the *opencv-python bindings* license (OpenCV-Python is MIT-licensed by its maintainer), **not** the OpenCV library license |
| `LICENSE-3RD-PARTY.txt` | 178 KB | the real inventory of everything inside `cv2/` |

**Evidence from `cv2/LICENSE-3RD-PARTY.txt`:**
`LICENSE-3RD-PARTY.txt:1-2` — "OpenCV library is redistributed within opencv-python package… Apache License Version 2.0" (OpenCV itself).
`LICENSE-3RD-PARTY.txt:243-249` — "FFmpeg is redistributed within **all** opencv-python packages… This license applies to the above library binaries in the directory cv2/" followed immediately by the text of the **GNU Lesser General Public License Version 2.1** (`:250-707`). No GPLv2/GPLv3 text follows that header.
`LICENSE-3RD-PARTY.txt:710-716` — LGPL-3 applies only to "Qt 5 … non-headless … Linux and macOS" and macOS-only libs; irrelevant on Windows headless.

**Evidence from the FFmpeg DLL itself** (ASCII string scan of
`cv2/opencv_videoio_ffmpeg4120_64.dll`). The embedded build/configure string is:

```
--enable-cross-compile --arch=x86_64 --target-os=mingw32 --cross-prefix=x86_64-w64-mingw32-
--pkg-config=pkg-config --enable-static --enable-avresample --enable-w32threads
--enable-libopenh264 --enable-libvpx --disable-filters --disable-bsfs --disable-programs
--disable-debug --disable-cuda --disable-cuvid --disable-nvenc --enable-libaom
--prefix=/build/ffmpeg_x86_64/install
```

and the library self-reports its license at runtime:

```
libavformat license: LGPL version 2.1 or later
libavcodec  license: LGPL version 2.1 or later
libswresample license: LGPL version 2.1 or later
libswscale  license: LGPL version 2.1 or later
libavutil   license: LGPL version 2.1 or later
```

There is **no** `--enable-gpl`, **no** `--enable-nonfree`, **no** `--enable-version3`, and no
`libx264` / `libx265` / `libxvid` / `libass` / `libfdk-aac` string anywhere in the module.

**`cv2.getBuildInformation()` corroborates:**

```
Video I/O:
  FFMPEG: YES (prebuilt binaries)   avcodec 58.134.100 / avformat 58.76.100 / avutil 56.70.100
  GStreamer: NO   DirectShow: YES
3rdparty dependencies: libprotobuf ade ittnotify libjpeg-turbo libwebp libpng libtiff
                       libopenjp2 IlmImf zlib ipphal ippiw ippicv
  Non-free algorithms: NO
```

**Runtime confirmation:** `cv2.VideoCapture("assets/generated/demo-walkthrough.mp4")` →
`opened: True`, `backend name: FFMPEG`, `fps: 25.0`, `frames: 450.0`, first frame
`(720, 1280, 3)`. So the bundled FFmpeg **is** the code path the product uses to decode video.

**Verdict — 5.1:**

* The OpenCV library is **Apache-2.0**; OpenCV-Python's own bindings are **MIT**.
* The vendored FFmpeg build is **LGPL-2.1-or-later** (configure line + self-reported
  `libav*  license: LGPL version 2.1 or later`). The only third-party codecs compiled in are
  **OpenH264 (BSD-2-Clause), libvpx (BSD-3-Clause) and libaom (BSD-2-Clause)** — all permissive, none GPL.
* **Not a GPL build.** The LGPL-2.1 obligations are: (a) ship the LGPL text, (b) state the use of
  the library and its version, (c) if *you* modify FFmpeg, publish those modifications, (d) allow the
  user to relink/replace the library. This project **does not modify** OpenCV or FFmpeg; the FFmpeg
  build ships as a separate dynamically loaded DLL from the wheel. Under **source distribution +
  user-installed dependencies** (this release), *none* of these obligations attach to this project:
  the wheel and its FFmpeg DLL are fetched by `pip` from PyPI directly to the user's disk and the
  FFmpeg binary is simply not redistributed by us. They attach to the wheel vendor (opencv-python's
  maintainer / py OpenCV build), who includes `LICENSE-3RD-PARTY.txt` exactly for this reason.
* One decoding-only nuance: FFmpeg decodes H.264/MPEG-4 itself; those are **not** GPL-only even in
  the FFmpeg sources (only the *libx264/libx265 encoders* carry GPL). Nothing here is encumbered.

### 5.2 PyAV wheel — `av==19.0.2`

**What is in the wheel:**

| Artifact | Size | Note |
|---|---|---|
| `av-19.0.2.dist-info/licenses/LICENSE.txt` | 1.5 KB | **BSD-3-Clause** — PyAV bindings only |
| `av.libs/avcodec-63-*.dll` | 19.6 MB | vendored FFmpeg 9.x libavcodec |
| `av.libs/avformat-63-*.dll`, `avfilter-12-*.dll`, `avutil-61-*.dll`, `swscale-10-*.dll`, `swresample-7-*.dll`, `avdevice-63-*.dll` | — | vendored FFmpeg 9.x libraries |
| `av.libs/libx264-165-*.dll` | 2.27 MB | libx264 — **GPL-2.0-or-later** |
| `av.libs/libx265-*.dll` | 12.8 MB | libx265 — **GPL-2.0-or-later** |
| `av.libs/libvpx-1-*.dll`, `libSvtAv1Enc-*.dll`, `libdav1d-*.dll`, `libopus-0-*.dll`, `libvmaf-*.dll`, `libvpl-*.dll`, `libwebp*.dll`, `libsharpyuv-*.dll`, `libiconv-2-*.dll`, `libgcc_s_seh-1-*.dll`, `libstdc++-6-*.dll`, `libwinpthread-1-*.dll`, `zlib1-*.dll` | — | supporting DLLs (permissive / LGPL runtimes) |

**There is no `av.libs/*LICENSE*` and no FFmpeg `COPYING`/`COPYING.LGPLv2.1`/`COPYING.GPLv2` file in
the wheel.** The only license text shipped is PyAV's own BSD-3-Clause and the `AUTHORS` files.
A `delvewheel` repair log (`av-19.0.2.dist-info/DELVEWHEEL`) confirms these DLLs were bundled from
`C:\cibw\vendor\bin` at wheel-build time.

**Evidence from the vendored libavcodec DLL** — embedded configure string (verbatim, one line):

```
--disable-static --enable-shared --libdir=/c/cibw/vendor/lib --prefix=/c/cibw/vendor
--disable-programs --disable-doc --disable-libxml2 --disable-lzma --disable-libtheora
--disable-libfreetype --disable-libfontconfig --disable-libbluray --disable-libopenjpeg
--enable-mediafoundation --enable-version3 --disable-alsa --disable-gnutls --enable-libdav1d
--enable-libmp3lame --enable-libopus --enable-libsvtav1 --enable-libvmaf --enable-libvpx
--enable-libwebp --disable-libxcb --enable-zlib --enable-libx265 --enable-libx264 --enable-nvenc
--enable-nvdec --enable-amf --enable-libvpl --disable-encoder='avui,dca,mlp,opus,s302m,sonic,…'
--disable-decoder=sonic --disable-libjack --disable-indev=jack --disable-filter=gfxcapture
```

`av.library_versions` → `{'libavutil': (61,1,102), 'libavcodec': (63,1,102), 'libavformat':
(63,1,102), 'libavdevice': (63,1,102), 'libavfilter': (12,1,102), 'libswscale': (10,1,102),
'libswresample': (7,1,102)}` — FFmpeg 9.x, consistent with the DLL names.

**Runtime confirmation:** `av.Codec('libx264', 'w').is_encoder == True`; opening a libx264 encoder
with `{'preset':'ultrafast'}` succeeds; encoding frames and muxing them produces a real MP4
(`1470 bytes`, `ftyp` box). So libx264 **is compiled in, loaded and functional** in the installed
wheel — it is not a stale DLL.

**What the product does with it** (`backend/openinspect/vision/h264.py`):
`_probe_h264()` calls `av.CodecContext.create("libx264", "w")` **at module import**, and
`backend/openinspect/vision/h264.py:46` sets `H264_AVAILABLE` from that probe — importing the
module **loads `libx264` into the process and opens a 64×64 encoder context once**. That happens on
every backend start, because `vision_runtime.py:37` imports `H264_AVAILABLE` unconditionally.

The codec choice is `backend/openinspect/vision_runtime.py:42`:
`codec = os.environ.get("OIV_STREAM_CODEC", "jpeg").lower()`, and `self.stream_prefer_h264 = codec
== "h264" and H264_AVAILABLE`. **Default `OIV_STREAM_CODEC` is `jpeg`**
(`README.md:269`, `README.zh-CN.md:220` agree). In the default configuration the *stream* path
therefore uses `cv2.imencode(".jpg", …)` and never calls `encode_h264_b64`.

**Verdict — 5.2:**

* The PyAV bindings are **BSD-3-Clause**; the vendored FFmpeg is built **`--enable-version3
  --enable-libx264 --enable-libx265`**, i.e. the **GPLv3-flavoured ("version3", GPL-2.0-or-later /
  GPL-3.0) build**. `--enable-version3` upgrades the LGPL license of the FFmpeg libraries to GPL-3.0
  where GPLv3 components are enabled; combined with libx264/libx265 (GPL-2.0-or-later) the effective
  terms of that FFmpeg build are **GPL-2.0-or-later**. **libx264 and libx265 are GPL, not LGPL.**
* **The GPL component is no longer loaded in the default configuration (Phase 4 fix).** The audit
  found that `vision/h264.py` instantiated a libx264 encoder context at *import* time, so the GPL
  library was loaded in-process on every start even with `OIV_STREAM_CODEC=jpeg`. That is fixed:
  * `h264.py` no longer imports `av` at module level and no longer probes at import;
  * `probe_h264()` is **lazy** and returns `False` unless `OIV_ALLOW_GPL_CODECS=1` is set;
  * `VisionRuntime` therefore runs `stream_prefer_h264 = False` by default, and the JPEG encoder
    (`cv2.imencode`) is used;
  * the tests in `backend/tests/test_phase4_licensing.py` assert that importing the module and
    creating a `FrameEncoder` leave `sys.modules['av']` unset.
  With the default configuration the process executes **no GPL code at all** — the runtime stack is
  OpenCV (Apache-2.0 + its LGPL FFmpeg) + ONNX Runtime (MIT) + NumPy (BSD) + the Python/web stack.
* **Using H.264 requires an explicit acknowledgement.** Setting `OIV_STREAM_CODEC=h264` alone is not
  enough: `OIV_ALLOW_GPL_CODECS=1` must also be set, and the service logs
  "H.264 streaming enabled with GPL-licensed libx264". An operator who does this accepts the GPL
  obligation for the resulting distribution (U-01 stays open only for that opt-in path).
* **No `LICENSE`/`COPYING` for FFmpeg/libx264/libx265 is shipped inside the PyAV wheel.** The
  project cannot reproduce the GPL text from its own dependency set — it must carry the license
  texts itself if it ever bundles the wheel. Recorded as §8 (U-02).
* Also note `libvpx` and `libdav1d` are compiled in (permissive), and `--enable-nvenc/nvdec/amf/vpl`
  are enabled but are hardware-accelerated paths only, not separately-licensed binaries.

### 5.3 ONNX Runtime 1.32.0

| Item | Value | Evidence |
|---|---|---|
| Version | 1.32.0 | `pip list`, `onnxruntime.__version__` |
| License | **MIT** | `onnxruntime/LICENSE` → "MIT License / Copyright (c) Microsoft Corporation"; METADATA `License: MIT License`, `Classifier: MIT` |
| Available EPs | `AzureExecutionProvider`, `CPUExecutionProvider` | `onnxruntime.get_available_providers()` |
| Bundled third-party inventory | `onnxruntime/ThirdPartyNotices.txt` (341 KB, 70 sections) | header: "This software incorporates material from third parties…" |
| License mix in that inventory | Apache-2.0 (21 notices), MIT (11), BSD-2/3-Clause, NCSA/UIUC (LLVM), MPL-2.0 (mbedTLS) | grouped count over the notice sections |
| GPL presence | **None.** The only "GPL" strings are the MPL-2.0 definition of "Secondary License" (line 446) and the mbedTLS dual-license note ("Apache License 2.0 **OR** the GNU General Public License, version 2 or later. **This distribution uses Mbed TLS under the Apache License 2.0**", lines 5529-5531) | `Select-String 'GPL'` on the notices file |
| Notable components | `ggml-org/ggml` (MIT), `protocolbuffers/protobuf` (BSD-3), `Eigen` (MPL-2.0, used under MPL), `intel/dnnl` (Apache-2.0), `onnx` (Apache-2.0), `NumPy License`, `Pytorch / Caffe2` (BSD-3), `google/XNNPACK` (BSD-3), `KleidiAI` (Apache-2.0) | section titles |
| Wheel metadata gap | **`onnxruntime-1.32.0.dist-info` ships no `LICENSE` and no `licenses/` directory** (only METADATA/entry_points/RECORD/WHEEL) | directory listing |

Because the wheel's METADATA carries only `License: MIT`, a naive license scanner will report
"MIT" for ONNX Runtime and miss the 70-component inventory above. `ThirdPartyNotices.txt` inside
the package directory is the authoritative document and must travel with any binary bundle; its
Apache-2.0/MIT/BSD sections are permissive and impose no reciprocity.

### 5.4 NumPy 2.2.6

| Item | Value | Evidence |
|---|---|---|
| Version / license | 2.2.6 / **BSD-3-Clause** | `numpy/LICENSE.txt` ("Copyright (c) 2005-2024, NumPy Developers… Redistribution and use…") |
| Wheel-bundled native libs | `numpy.libs/libscipy_openblas64_-*.dll` (20.4 MB), `numpy.libs/msvcp140-*.dll` | directory listing |
| Declared components of that DLL | **OpenBLAS** (BSD-3-Clause), **LAPACK** (BSD-3-Clause-**Attribution**), LAPACK `libscipy_openblas` build notes | `numpy/LICENSE.txt` "This binary distribution of NumPy also bundles the following software… Name: OpenBLAS … License: BSD-3-Clause … Name: LAPACK … License: BSD-3-Clause-Attribution" |
| Other vendored sources | `lapack-lite` (BSD-3), `dragon4` (MIT), `libdivide` (Zlib) | same file |
| GPL | none | no GPL/AGPL string matches in the license file |

**Watch-out:** `BSD-3-Clause-Attribution` (LAPACK's `$COPYRIGHT$` clause) is a BSD variant with an
**attribution requirement** — the LAPACK copyright notice must be reproduced in documentation when
the binary is redistributed. Under source+X-pip distribution there is nothing to do; in a binary
bundle it must be listed. `msvcp140.dll` is Microsoft's Visual C++ runtime, distributed under
Microsoft's redistributable license (not an OSS license) — a binary bundle needs to check its terms.

### 5.5 Cross-cutting: what changing the distribution model would change

| Scenario | FFmpeg (OpenCV wheel) | FFmpeg+libx264 (PyAV wheel) | ONNX Runtime | NumPy/OpenBLAS |
|---|---|---|---|---|
| **A. Source on GitHub, user runs `pip install -r requirements.txt`** (this release) | user downloads the wheel from PyPI; the LGPL FFmpeg reaches the user without passing through this project → **no obligation on this project** | same; the GPL FFmpeg+libx264 reaches the user from PyPI, which publishes it, not us → **no obligation on this project** | same | same |
| **B. Vendor a `wheels/` folder, a `venv/`, a zip/exe/installer, or a container image** | must ship `LICENSE-3RD-PARTY.txt` (LGPL-2.1 text), state the FFmpeg use/version, and offer a relink route | must ship **GPL-2.0 text + FFmpeg COPYING + x264/x265 notices**, and the GPL question about *distributing the whole combined bundle* becomes real → the honest answer is "publish under GPL" or "replace PyAV with a build without libx264/libx265, e.g. `--disable-gpl`" | must ship `ThirdPartyNotices.txt` | must reproduce the LAPACK attribution notice and Microsoft runtime terms |
| **C. Serve it to customers (SaaS/cloud)** | GPL obligations do not normally attach to software used and not conveyed | same | same | same |

Scenario **A** is the one described in the README install path. Scenario **B** is where §5, §6 and
§8 of this document become mandatory reading.

---

## 6. Release obligations (source distribution, dependencies installed by the user)

For the declared 0.1.x distribution model (GitHub source only; `pip`/`pnpm` install from public
registries; weights fetched by `scripts/fetch_models.py`), the concrete obligations are:

1. **MIT license of the project** — `LICENSE` at the repository root must be present (it is) and
   any `frontend/dist` artifact you publish must retain it if it is shipped outside the repo tree.
2. **Model weights (Apache-2.0, SSD MobileNetV1)** — keep `MODEL_LICENSES.md` and the
   `license_name`/`license_url`/`source_url` metadata in `backend/openinspect/vision/catalog.py`
   (`catalog.py:37-39`). Apache-2.0 does not require a `NOTICE` file for this artifact (none is
   distributed by the model hub — **no `NOTICE` file exists in this repository or in
   `backend/models/`**), but the attribution paragraph in `MODEL_LICENSES.md` §1 satisfies §4(b)/§4(c)
   of the Apache-2.0 license. Do **not** delete the model section of this document.
3. **Third-party *texts* — not required for a pure source distribution**, because no third-party
   binary is conveyed. Nevertheless, this document is what a corporate consumer's compliance review
   will ask for, so keep it accurate. If the release archive ever gains `backend/.venv/`,
   `node_modules/`, a wheel, a zip, an `.exe`, an app bundle or a Dockerfile that installs at build
   time and ships the result, **scenario B in §5.5 applies** and you must add:
   * LGPL-2.1 text + FFmpeg notice (OpenCV wheel, `cv2/LICENSE-3RD-PARTY.txt` covers this);
   * **GPL-2.0 text + libx264/libx265/FFmpeg notices (PyAV wheel)** — see U-02;
   * `onnxruntime/ThirdPartyNotices.txt` (the MIT `LICENSE` alone is insufficient);
   * OpenBLAS/LAPACK BSD-3-Clause-Attribution notices and Microsoft VC++ runtime terms;
   * OFL-1.1 licence text for the two `@fontsource-variable/*` fonts and ISC text for Lucide (both
     are already carried by the packages in `node_modules` and inlined into `dist`);
   * certifi's MPL-2.0 notice.
4. **Assets** (§7) — the COCO demo stills are **not** cleared for redistribution. Either drop
   `assets/vision/samples/` and `assets/generated/` from the release archive, or replace them with
   self-shot footage. `assets/generated/` is already `.gitignore`d (`.gitignore:31`); the six
   stills are **not** ignored and are tracked, which is recorded as U-04.
5. **No YOLO/Ultralytics artifacts** — `backend/models/*yolo*`, `backend/models/*ultralytics*`,
   `*.pt` are already git-ignored (`.gitignore:39-42`) and rejected in `MODEL_LICENSES.md` §2. Keep
   that block.
6. **Do not add a GPL/AGPL dependency** without reopening this document. The project is MIT; a
   single GPL *linkable* dependency in a future binary bundle would force a relicensing decision.

---

## 7. Asset provenance (release candidate 0.1.0)

### 7.1 Demo / test imagery — synthetic, MIT (original work)

`assets/vision/samples_synthetic/` contains three generated scenes
(`demo-scene-wide.png`, `demo-scene-left.png`, `demo-scene-right.png`) plus
`LICENSE.json`, produced by `scripts/make_synthetic_assets.py` from OpenCV/NumPy
drawing primitives. **They contain no third-party imagery** and are licensed
under the project's MIT licence. The demo clip `assets/generated/demo-synthetic.mp4`
is rendered from the same scene by the same script.

`assets/generated/` is git-ignored and regenerable:
`python scripts/make_synthetic_assets.py --video`.

### 7.2 COCO val2017 stills — REMOVED from the release

The Phase 1–4 releases used six COCO val2017 photographs
(`000000000139/285/632/724/776/785.jpg`). Their SHA-256 values were recorded, and
their redistribution licence was investigated:

> **COCO terms of use** (https://cocodataset.org/dataset/termsofuse.htm):
> *"The COCO Consortium does not own the copyright of the images. Use of the
> images must abide by the Flickr Terms of Use."* Only the **annotations** are
> licensed CC BY 4.0.

Per-image Flickr licence metadata was not available for the six files, so a
redistribution claim could not be substantiated. Rather than label them with a
licence they do not carry, **the six files were removed from the release
candidate** (archived locally under `artifacts/removed-coco-samples/`, which is
git-ignored and never shipped). Every code, test, script and document reference
now points at the synthetic set.

| Former file | SHA-256 (recorded while auditing) | Status |
|---|---|---|
| `000000000139.jpg` | `ffe0f0cec3b2e27aab1967229cdf0a0d7751dcdd5800322f0b8ac0dffb3b8a8d` | removed |
| `000000000285.jpg` | `f3a2974ce3686332609124c70e3e6a2e3aca43fccf1cd1bd7c5c03820977f57d` | removed |
| `000000000632.jpg` | `a4cd7f45ac1ce27eaafb254b23af7c0b18a064be08870ceaaf03b2147f2ce550` | removed |
| `000000000724.jpg` | `5c0e559c75d3969c8e3e297b61f61063f78045c9d4802b526ba616361f3823fd` | removed |
| `000000000776.jpg` | `1dd31e9059c491992be2f562624eb4093e17aee08b4f7baf5ff9ea24543b0a33` | removed |
| `000000000785.jpg` | `83981537a7baeafbeb9c8cb67b3484dc26433f574b3685d021fa537e277e4726` | removed |

`assets/vision/samples/README.md` documents the removal for anyone arriving from
an older checkout.

### 7.3 Other assets

| Asset | Provenance | Licence |
|---|---|---|
| `docs/screenshots/*.png` | Captured by this project (Playwright of the console) | MIT |
| Frontend icons (`lucide-react`) | npm package | ISC |
| Fonts (`@fontsource-variable/inter`, `@fontsource-variable/jetbrains-mono`) | npm packages | SIL OFL 1.1 |
| Demo scene component (`DemoScene`) | Procedurally generated SVG in source | MIT |
| `frontend/public/favicon.svg` | Authored in this project | MIT |

## 8. Unresolved / to be confirmed

These items could **not** be proven with the evidence reachable on this machine. They are open
blockers for a blanket "commercially compliant" claim; none of them is confirmed *non-compliant*
either.

| ID | Item | Why it is unresolved | What would close it |
|---|---|---|---|
| **U-01** | ~~GPL libx264 loaded in-process at startup without being used~~ — **RESOLVED in Phase 4**: the probe is lazy and gated behind `OIV_ALLOW_GPL_CODECS=1`; the default configuration never imports PyAV or touches libx264 (asserted by `test_phase4_licensing.py`). Remaining open question only for the **opt-in** H.264 path: an operator who enables it accepts the GPL obligation for that distribution. | Deployers enabling `OIV_STREAM_CODEC=h264` must review GPL-2.0 obligations themselves. |
| **U-02** | PyAV wheel ships **no GPL/FFmpeg license text** (no `COPYING`, `COPYING.LGPLv2.1`, `COPYING.GPLv2`, no `licenses/` for the vendored libs). | Confirmed by listing `av.libs/` and `av-19.0.2.dist-info/`: only PyAV's BSD-3-Clause. The license texts for libx264/libx265/FFmpeg cannot be sourced from the dependency set. | Add `THIRD_PARTY_LICENSES.md`-adjacent assets containing the GPL-2.0 text and the FFmpeg COPYING text before *any* binary bundle (scenario B). For source-only distribution, no action. |
| **U-03** | OpenCV wheel `cv2/LICENSE.txt` is **MIT** (opencv-python bindings) while the previous revision of this document listed "Apache-2.0" for the whole `opencv-python-headless` row. | Both are true at different layers: bindings MIT, OpenCV library Apache-2.0, FFmpeg LGPL-2.1. Recorded here; a scanner that reads only `cv2/LICENSE.txt` will say MIT and a scanner that reads only METADATA will say Apache-2.0. | Nothing to fix in code; keep §5.1 as the authoritative description and cite it in any external license report. |
| **U-04** | ~~Per-image licence of the six COCO demo stills unknown~~ — **RESOLVED in Phase 5**: the stills were removed from the release candidate and replaced by MIT-licensed synthetic scenes (§7.1/§7.2). No COCO imagery ships. | No exposure in the release tree. | — |
| **U-05** | `jinja2` 3.1.6 and `reportlab` 5.1.3 are declared dependencies that the code never imports. | Verified by grep across `backend/openinspect` and by the absence of any `.j2/.jinja/.html` template; exports use `csv`/`json` only. License-wise they are BSD, so harmless. | Remove both lines from `backend/requirements.txt` and regenerate `requirements.lock.txt` (a dependency change, therefore **not** done by this audit), or document why they are retained. |
| **U-06** | `requirements.txt` conflates runtime and test dependencies (pytest / pytest-asyncio / httpx appear in the same list as fastapi/numpy). | `backend/requirements.txt:28-31`; no import of pytest/httpx anywhere under `backend/openinspect/`. pytest-asyncio is additionally unused by the test suite (`grep -r pytest_asyncio backend/tests` → no match; `backend/pytest.ini` sets no `asyncio_mode`). | Split into `requirements.txt` (runtime) + `requirements-dev.txt` (tests), or state clearly in the README that `requirements.txt` is a full-dev environment. |
| **U-07** | `packaging` is dual-licensed `Apache-2.0 OR BSD-2-Clause`; `colorama` METADATA has no `License-Expression` (only a BSD classifier + LICENSE.txt); `PyYAML`/`sympy`/`mpmath`/`pyreadline3` declare "BSD"/"MIT" via legacy `License:` strings rather than `License-Expression`. | Legacy metadata cannot be normalized automatically; the shipped `LICENSE` files were checked and are MIT/BSD. | Acceptable; re-check on upgrade if a `License-Expression` appears. |
| **U-08** | `.npmrc` pins the npm registry to `https://registry.npmmirror.com` (a third-party mirror), not the canonical `registry.npmjs.org`. | Repository-root `.npmrc` line 1. Checksums in `pnpm-lock.yaml` protect integrity, and license metadata comes from the same lockfile, so this is a supply-chain observation rather than a licensing one. | Consider documenting the mirror choice in the README so consumers know the lockfile was produced against a mirror. |
| **U-09** | No `NOTICE` file for the Apache-2.0 model weights, and no `LICENSES/` directory of per-dependency texts. | Apache-2.0 §4(d) only requires a `NOTICE` **if the work contains one**; the Hugging Face repo ships none, and `MODEL_LICENSES.md` carries the attribution. | Fine for source distribution; revisit if an Apache-2.0-licensed *binary* bundle is produced. |
| **U-10** | GPU path (`onnxruntime-gpu`, CUDA/cuDNN) is documented as optional but its licenses were not reviewed (the package is not installed here). | `onnxruntime.get_available_providers()` → only Azure + CPU. | If GPU support ships, audit the NVIDIA CUDA EULA / cuDNN terms separately; they are proprietary. |

**Nothing in this document should be read as "license-cleared for commercial redistribution of a
binary bundle."** It is an accurate inventory of a **source distribution** whose dependencies the
user installs themselves.

---

## 9. Product license

Project code is **MIT** (`LICENSE`). That grant covers only first-party code; every component in
§1-§5 remains under its own license and its own terms apply. The model weights are Apache-2.0
([MODEL_LICENSES.md](MODEL_LICENSES.md)); they are a distinct grant from the code.
