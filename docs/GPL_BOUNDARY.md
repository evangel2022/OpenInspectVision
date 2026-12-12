# GPL / codec boundary — release candidate 0.1.0

> OIV-005 §二.2. Describes exactly which codec components exist, when they load,
> and what obligations arise for each distribution form. Evidence is produced by
> `scripts/verify_gpl_boundary.py` (`artifacts/phase5/gpl-boundary.json`).

## 1. The component in question

`av` (PyAV) 19.0.2 ships a vendored **FFmpeg build configured with GPL
components**: `--enable-version3 --enable-libx264 --enable-libx265`, and the wheel
contains `libx264-165.dll` and `libx265.dll`. Those two libraries are
**GPL-2.0-or-later**, which makes that FFmpeg build effectively GPL-2.0-or-later
for the parts that link them.

By contrast the OpenCV wheel's own FFmpeg
(`opencv_videoio_ffmpeg4120_64.dll`) is an **LGPL** build
(`--enable-libopenh264 --enable-libvpx --enable-libaom`, no `--enable-gpl`), and
`cv2` reports `libavcodec license: LGPL version 2.1 or later`. Video *decoding*
therefore uses LGPL code only.

## 2. What loads, and when

| Path | Uses | Default configuration |
|---|---|---|
| Video/​image **decoding** | OpenCV (`cv2`) + its LGPL FFmpeg | **always used** — LGPL only |
| Frame **encoding** for the live WebSocket stream | `cv2.imencode(".jpg")` | **always used** — no GPL code |
| Optional **H.264** stream encoder | PyAV → libx264 (GPL) | **never loaded** |
| Inference | ONNX Runtime (MIT) | CPU provider |

### Enforcement in code

`backend/openinspect/vision/h264.py`:

* imports **no** `av` at module import time;
* `probe_h264()` returns `False` immediately unless
  `OIV_ALLOW_GPL_CODECS` is truthy **and** the caller asked for H.264;
* `encode_h264_b64()` and `FrameEncoder(prefer_h264=True)` both call
  `probe_h264()`, so the libx264 encoder context is only created after the
  acknowledgement;
* `VisionRuntime` sets `stream_prefer_h264 = (codec == "h264") and probe_h264()`.

`OIV_STREAM_CODEC` defaults to `jpeg`; `OIV_ALLOW_GPL_CODECS` defaults to unset.

## 3. Verification (automated)

`scripts/verify_gpl_boundary.py` starts from a **clean interpreter** for each
import check and inspects the running service:

| Check | Result |
|---|---|
| `import openinspect.vision.h264` → `av` in `sys.modules` | **False** |
| `import openinspect.vision.pipeline` → `av` in `sys.modules` | **False** |
| `import openinspect.app` → `av` in `sys.modules` | **False** |
| default env: `gpl_acknowledged()` | `False` |
| default env: `probe_h264()` | `False` |
| default env: `av` imported by the probe | `False` |
| running service diagnostics status | `ok` |
| running service usable model | `ssd-mobilenet-v1-coco` |
| running service session state | `idle` (idle service, no codec exercised) |

Backed by `backend/tests/test_phase4_licensing.py` (5 tests) in the regular suite.

## 4. How to enable H.264 (and what it costs you)

```powershell
$env:OIV_STREAM_CODEC = "h264"
$env:OIV_ALLOW_GPL_CODECS = "1"
.\scripts\start.ps1
```

The service logs
`WARNING … H.264 streaming enabled with GPL-licensed libx264 (acknowledged via OIV_ALLOW_GPL_CODECS)`.
Setting only `OIV_STREAM_CODEC=h264` is **not** enough; the service keeps using
JPEG and logs that H.264 is disabled.

**By enabling it you (the deployer) take on the GPL obligation for your
distribution.** If you redistribute the resulting system to third parties, the
GPL requires that they receive the corresponding source of the GPL components
under GPL terms. This project does not and cannot grant that right for you.
H.264 in a browser also normally requires MP4-fragment muxing, which 0.1.x does
not implement — enabling the switch currently produces raw access units, so the
practical benefit today is experimental only.

## 5. License boundaries by distribution form

| Distribution form | What ships | GPL exposure | Obligations |
|---|---|---|---|
| **A. Source release (this release candidate)** | Python + TypeScript source, docs, synthetic assets. **No wheels, no FFmpeg, no PyAV binaries, no model weights.** | **None in the distributed files.** `av` is only something the user installs from PyPI if they keep `requirements.txt` as-is, and the default runtime never loads it. | MIT LICENSE for this project; reproduce third-party notices for anything you redistribute yourself. |
| **B. Dependency installation by the user** | PyPI resolves `av==19.0.2` into *their* environment. | The GPL binaries land on the user's machine, installed by them, under the wheel's own terms. They are **not distributed by this project**. | The user's own use of the GPL parts is between them and the GPL; this project neither ships nor relicenses them. |
| **C. Future binary bundling** | If anyone ever packages this project *together with* PyAV/libx264 | **Triggers GPL for the bundle.** | The bundler must (a) provide the complete corresponding source of the GPL components, (b) include GPL/FFmpeg/x264 licence texts (the PyAV wheel ships none), (c) not add restrictions on top. **Recommendation: do not bundle — ship source and let the user install dependencies, or drop `av` entirely.** |

### Why `av` is listed in `requirements.txt`

It is declared because the H.264 *option* exists and the module must be
importable when an operator opts in. The default runtime does not import it, so
having it installed does **not** execute GPL code. Removing it from
`requirements.txt` would turn the optional path into a hard "not installed"
error; that trade-off is documented here so a future maintainer can decide.

## 6. Residual items

| ID | Item | Status |
|---|---|---|
| G-1 | The PyAV wheel ships no GPL/FFmpeg/libx264 licence texts. | Only matters for form **C**. Recorded in `THIRD_PARTY_LICENSES.md` §5.2/U-02. |
| G-2 | Enabling H.264 produces access units that browsers cannot decode standalone. | Documented; the option is experimental in 0.1.x. |
| G-3 | `libx265` is also in the wheel but never referenced by this project. | Covered by the same gate: it is only reachable if `av` is imported, which is gated. |
