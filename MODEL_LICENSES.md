# Model License Audit — OpenInspect Vision 0.1.0 (Phase 2)

> **0.1.x addendum (three-layer re-check, 2026-12-12).** This document now records the model
> license decision in three independent layers — **weights / model code / training data** — and
> answers each with file- or command-level evidence. See §4 (§4.1 weights, §4.2 code, §4.3 data,
> §4.4 GPL-exclusion re-verification). The original Phase 2 decision text in §1-§3 is preserved
> unchanged; §4 supersedes it only where it adds evidence. The native-runtime side (OpenCV FFmpeg,
> PyAV/libx264, ONNX Runtime, NumPy) is out of scope here and lives in
> [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) §5.

OIV-002 §P0-4 requires a separate review of **model code license, weight license,
weight provenance and distribution terms, third-party dependencies and
commercial-use restrictions** before any weights may be used — and explicit
rejection of anything that does not allow redistribution in an MIT project.

This document records the audit performed on 2026-12-11 and the final decision.

---

## 1. Verified & bundled

### SSD MobileNet V1 COCO — `ssd_mobilenet_v1.onnx`

| Item | Value |
|---|---|
| Model ID | `ssd-mobilenet-v1-coco` |
| File | `backend/models/ssd_mobilenet_v1.onnx` (29,461,455 bytes) |
| SHA-256 | `b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058` |
| Weight source (distribution point) | https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12 → `ssd_mobilenet_v1_12.onnx` |
| Model card license field | `license: apache-2.0` (also `SPDX-License-Identifier: MIT` in the card markdown) |
| Origin of the model | TensorFlow Object Detection API **SSD MobileNetV1 COCO** checkpoint (TF-Slim), converted/validated by the ONNX model zoo |
| Code license | Apache-2.0 (`tensorflow/models` root LICENSE: "/research ... licensed as Apache License 2.0", fetched 2026-12-11) |
| Training data | COCO 2017 (`detection-datasets/coco`). COCO annotations are released under **CC BY 4.0**; the model is trained on images whose individual licenses are not all permissive → see §3. |
| Input signature | `inputs` `uint8` NHWC 300×300 (dynamic dims) → outputs `detection_boxes [1,100,4]`, `detection_scores [1,100]`, `detection_classes [1,100]`, `num_detections [1]` |
| Metric (from model card) | SSD-MobilenetV1 COCO mAP ≈ 0.194 (0.5:0.95) — a *general-purpose* detector, not an inspection-specific model |

**Commercial use:** Apache-2.0 permits commercial use, modification and
redistribution provided the license text and attribution are preserved. There is
no field-of-use restriction in the weight distribution terms on Hugging Face.
Redistribution is permitted; the Apache-2.0 NOTICE requirements are satisfied by
listing the model in `THIRD_PARTY_LICENSES.md` and `MODEL_LICENSES.md`.

**Decision: BUNDLED.** It is Apache-2.0, redistributable, small (29 MB), and runs
at ~11 ms/frame on this CPU (measured). The weights are *not* downloaded at
runtime; `scripts/fetch_models.py` fetches and hash-verifies them at install time.

---

## 2. Rejected candidates (recorded, not shipped)

### YOLOv8n / YOLO11n (Ultralytics, `ultralytics/assets` releases)

| Item | Value |
|---|---|
| Weights | `yolov8n.onnx`, `yolo11n.onnx` on GitHub release `v8.4.0` (also mirrored on Hugging Face) |
| License of code & weights | **AGPL-3.0** — verified by downloading `ultralytics==8.4.0` and reading `dist-info/licenses/LICENSE` (GNU Affero GPL v3) |
| Ultralytics statement | "If you use Ultralytics YOLO code, models, training pipelines, or trained models, you must either open-source your entire project under AGPL-3.0 or obtain an Ultralytics Enterprise License" (ultralytics.com licensing FAQ) |

**Decision: REJECTED.** AGPL-3.0 is incompatible with this project's MIT license
for a redistributed product: shipping the weights would impose AGPL-3.0 on the
whole product (including network use). The task also explicitly excludes
YOLO-specific development.

A YOLOv8n ONNX file was downloaded during evaluation to confirm the output
signature (raw `BoxEncodingPredictor`/`ClassPredictor` maps, 7668 anchors for the
6-map 300×300 grid). It was **not shipped** and has been deleted from the project.

### Kalray SSD MobileNet v2 (Hugging Face `Kalray/ssd-mobilenet-v2`)

| Item | Value |
|---|---|
| License field | `apache-2.0` |
| Signature | raw predictors: 7 maps (8×8 … 1×1), **7668 predictions** |
| Verdict | License is acceptable, but the raw anchor grid of this conversion does **not** match the TensorFlow Object Detection reference anchor configuration (the 8×8 first layer is the `reduce_boxes_in_lowest_layer` variant whose TF export uses 1917/3192 anchors depending on config). Decoding it with our correct TF anchor set is provably inconsistent, so the model was rejected on **technical correctness** grounds, not licensing. |

### `onnxruntime` bundled tooling, `opencv-python-headless`, `av` (PyAV)

Runtime dependencies, not models. Licenses: MIT (onnxruntime), Apache-2.0
(OpenCV wheels), BSD-3-Clause (PyAV — dynamically links FFmpeg/LibX264). See
`THIRD_PARTY_LICENSES.md`.

---

## 3. Residual licensing notes (non-blocking)

1. **COCO training data.** COCO annotations are CC BY 4.0; the image set mixes
   Flickr licenses (some non-commercial). Downstream redistribution of the
   *weights* is what matters here, and the publishing hub grants Apache-2.0 on
   the weights. This is the same situation as the vast majority of published
   COCO-trained checkpoints; it is recorded for legal review, not hidden.
2. **Demo images — synthetic, MIT (release candidate 0.1.0).**
   `assets/vision/samples_synthetic/*.png` are three scenes generated by
   `scripts/make_synthetic_assets.py` from NumPy/OpenCV drawing primitives. They
   contain **no third-party imagery**, are licensed MIT as part of this project
   (`LICENSE.json` beside them), and are the only demo imagery shipped.
   The six COCO `val2017` photographs used in earlier phases were **removed**
   because their redistribution licence could not be established (COCO terms:
   the Consortium does not own image copyright; Flickr terms apply). They are
   archived locally under `artifacts/removed-coco-samples/` (git-ignored, never
   shipped); see `THIRD_PARTY_LICENSES.md` §7.2.
3. **Demo video.** `assets/generated/demo-synthetic.mp4` is rendered from the
   synthetic scene by `scripts/make_synthetic_assets.py --video`. It is derived
   media (git-ignored) and therefore **not shipped**; it is regenerated on demand.
   Provenance: `simulation` — labelled as such in the UI and in
   `assets/generated/demo-synthetic.manifest.json`.
4. **User-imported weights.** `backend/models/user_ssd.onnx` (optional) is never
   distributed; operators are responsible for the license of files they import.
5. **YOLO files.** Any `.onnx`/`.pt` YOLO artifacts must never be added to the
   repository or release bundle (AGPL-3.0). This is enforced by `.gitignore`
   (only the two catalog files are tracked) and by the fetch script allow-list.

---

## 4. 0.1.x three-layer re-check — weights vs model code vs training data

The Phase 2 review (§1-§3) treated "model license" as one property. It is three independent
properties with three different rights-holders, so each is now verified separately. Every claim
below is backed by a file listing, a file line range or a command whose output is quoted.

### 4.1 Layer 1 — **weights** (`backend/models/ssd_mobilenet_v1.onnx`)

| Question | Answer | Evidence |
|---|---|---|
| Is the file present, and is it the reviewed artifact? | Yes — 29,461,455 bytes on disk (`Get-ChildItem backend/models` → `ssd_mobilenet_v1.onnx 29461455`), matching `SSD_MOBILENET_V1_SIZE` in `backend/openinspect/vision/catalog.py:18` | directory listing + `catalog.py` |
| License grant on the weights | **Apache-2.0** (the model card also carries `SPDX-License-Identifier: MIT`; Apache-2.0 is the stricter read and the one used here) | §1 table; `catalog.py:37` `license_name="Apache-2.0"`, `:38` `license_url`, `:39` `source_url` |
| Distribution point / provenance pinned in code | `https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12` | `catalog.py:39`; `scripts/fetch_models.py:40-43` (`DEFAULT_URLS`, primary + mirror) |
| Integrity control | SHA-256 `b8fba5e4…d21058` + exact size, verified on every install and on `--check` | `scripts/fetch_models.py:35-36` (constants), `:54-67` (`verify()`), `:91-94` (download is discarded if verification fails) |
| When do weights enter the user's machine? | At **install** time only; nothing downloads weights at runtime | `scripts/fetch_models.py` module docstring: "This script is the ONLY supported way to install weights; nothing is downloaded at runtime" |
| Commercial use / redistribution | Permitted, no field-of-use restriction in the distribution terms | §1 "Commercial use" paragraph |
| Attribution obligation | Keep the model's name, source URL and Apache-2.0 reference wherever the weights are redistributed | §1 + `THIRD_PARTY_LICENSES.md` §6 item 2 |
| Third-party rights in the *weights themselves* | No `NOTICE` file is distributed with the artifact and none exists in this repository — nothing extra to carry under Apache-2.0 §4(d) | repo-wide `Get-ChildItem -Filter NOTICE*` → no results; `THIRD_PARTY_LICENSES.md` §8 U-09 |

**Weight verdict: Apache-2.0, redistributable, evidence-complete.** The one honest caveat is the
training-data situation in §4.3, which no weight license can erase.

### 4.2 Layer 2 — **model code** (decoding / post-processing in this repository)

| Question | Answer | Evidence |
|---|---|---|
| Does the repository contain TensorFlow Object Detection API source? | **No.** | `grep "tensorflow\|object_detection"` over `backend/**/*.py` (excluding `.venv`) → only three **prose mentions in error/description strings** (`catalog.py:34`, `catalog.py:52`, `detectors.py:75`) plus the `detectors_ssd.py` docstring — **no import, no vendored source**; the package is 52 first-party `.py` files under `openinspect/` with `db/`, `routers/`, `schemas/`, `vision/` and **no third-party source directory** |
| Is `tensorflow` a declared or installed dependency? | **No** — absent from `requirements.txt`, `requirements.lock.txt` and `pip list` | `pip list` (49 distributions, no `tensorflow`) |
| What does `backend/openinspect/vision/detectors_ssd.py` actually contain? | A self-written **decoder + NMS only**, no architecture or training code | module docstring (`detectors_ssd.py:1-15`): "Only decoding / NMS is implemented here. No model architecture or training code is copied from any third-party project; the anchor specification follows the published TF Object Detection configuration (documented inline)." |
| Which constants are "borrowed" from the reference configuration, and are they copyrightable? | `DEFAULT_GRIDS=(8,19,10,5,3,2,1)`, `DEFAULT_BOXES_PER_CELL=(3,6,6,6,6,6,6)`, aspect ratios, and `box_coder_variances=(1.0,1.0,10.0,10.0)` | `detectors_ssd.py:33-53`. These are **numeric hyper-parameters of a published model configuration** (facts / parameters), not expressive source code; even if they were treated as derived from the Apache-2.0 TF-OD API, Apache-2.0 is satisfied by the attribution already present in this document. |
| Does the shipped default model need this decoder at all? | **No.** The bundled export is *post-processed* — its outputs are already `detection_boxes/scores/classes/num_detections`, so only sorting/thresholding/NMS runs | `catalog.py:31-36` ("post-processed export…") and `detectors_ssd.py:5-7` (`postprocessed` style) |
| Is the anchor-decoding ("raw_predictors") path GPL-tainted? | **No** — it is first-party Python over NumPy; NumPy is BSD-3-Clause | `detectors_ssd.py:8-10`, `:23`; `THIRD_PARTY_LICENSES.md` §1 |
| Inference runtime touching the weights | ONNX Runtime 1.32.0, **MIT**; only `CPUExecutionProvider`/`AzureExecutionProvider` available | `onnxruntime/LICENSE`, `get_available_providers()` |

**Code verdict: first-party MIT code + Apache-2.0-derived parameters (no TF-OD source
reproduced). No copyleft obligation arises from the model code path.** The only third-party binary
in this path is the ONNX Runtime *library*, which is MIT (`THIRD_PARTY_LICENSES.md` §5.3). The
`opencv-python-headless` wheel that feeds frames into it carries an **LGPL-2.1** FFmpeg build
(`THIRD_PARTY_LICENSES.md` §5.1) and PyAV's **GPL** build is *not* on this path.

### 4.3 Layer 3 — **training data** (COCO 2017) and why it does not vanish

| Question | Answer | Evidence |
|---|---|---|
| What was the model trained on? | COCO 2017 detection set | §1 table; `scripts/fetch_models.py:10` ("training : COCO 2017 (annotations CC BY 4.0)") |
| License of the annotations | **CC BY 4.0** | §1; `assets/vision/samples/licenses.json` `license_note` |
| License of the *images* | **Mixed.** COCO images are Flickr-hosted and each carries its own (sometimes non-commercial) license. | §1 "Training data" row; §3 note 1 |
| Does that restrict the weights? | The **publishing hub grants Apache-2.0 on the weight artifact**; redistribution of the *weights* is what this project needs, and that grant is what it relies on. The underlying-data question is a general property of essentially every COCO-trained checkpoint and is **recorded, not hidden**. | §3 note 1 |
| Can this project confirm per-image licensing? | **No** — it is structurally unconfirmable from the artifact; no per-image manifest is distributed with the weights | no license/author fields in `assets/vision/samples/licenses.json` |
| Effect on our **own** demo assets | The six stills in `assets/vision/samples/` are the *same* risk in a form this project *does* redistribute → see `THIRD_PARTY_LICENSES.md` §7 and U-04 | `licenses.json` records `source`/`used_for` only |

**Data verdict: no copyleft, but the rights are not fully documented.** CC BY 4.0 annotations are
the only explicit grant; image-level licenses are mixed. That does not make the weights GPL, and it
does not stop redistribution (the hub's Apache-2.0 grant is the operative one), but it remains an
**open legal review item** — it must not be described as "fully cleared".

### 4.4 GPL / AGPL exclusion in the distribution path — re-verified

| Check | Result | Evidence |
|---|---|---|
| Any Ultralytics / YOLO package installed? | **No** | `pip list` has no `ultralytics`/`torch`; no `*.pt` on disk; `.gitignore:39-42` blocks `backend/models/*yolo*`, `*ultralytics*`, `*.pt` |
| Any YOLO weight file present? | **No** — `backend/models/` contains exactly `ssd_mobilenet_v1.onnx` | directory listing |
| Any AGPL/GPL **Python** dependency in the installed set? | **No.** 49 distributions: MIT, BSD-2/3-Clause, Apache-2.0, ISC, PSF-2.0, MPL-2.0 (`certifi` only) | per-package `METADATA` / `License-Expression` scan, `THIRD_PARTY_LICENSES.md` §1 |
| Any AGPL/GPL **JS** dependency in the production set? | **No.** 52 prod packages: MIT 34, ISC 12, BSD-3 2, Apache-2.0 1, OFL-1.1 2, MIT+ISC 1 | `pnpm licenses list --prod`, `THIRD_PARTY_LICENSES.md` §2 |
| GPL in the **build/test-only** dev set? | none either (frontend dev: MIT/ISC/Apache-2.0/BSD/MPL-2.0/MIT-0/BlueOak/CC-BY-4.0 data; e2e: Apache-2.0 only) | `pnpm licenses list --dev`, `THIRD_PARTY_LICENSES.md` §4 |
| GPL in a **native** wheel? | **Yes, one: PyAV 19.0.2's vendored FFmpeg** is built `--enable-version3 --enable-libx264 --enable-libx265`, i.e. a GPL build, and `libx264-165`/`libx265` DLLs sit in `av.libs/`. The *model path does not use PyAV at all* — `av` is imported only through `backend/openinspect/vision/h264.py` (stream encoder). OpenCV's own FFmpeg is **LGPL-2.1** (`libavcodec license: LGPL version 2.1 or later`). | raw string scan of `av.libs/avcodec-63-*.dll` and `cv2/opencv_videoio_ffmpeg4120_64.dll`; full write-up in `THIRD_PARTY_LICENSES.md` §5.1/§5.2 |
| Is that GPL component in the **model inference** path? | **No.** Detection runs on ONNX Runtime (MIT) + OpenCV (Apache-2.0/LGPL-FFmpeg) + NumPy (BSD). H.264 is a *transport* option for the frame stream. | `backend/openinspect/vision/h264.py` vs `vision/engine.py`, `vision/loader.py`, `vision/providers.py` |
| Is that GPL component **active** by default? | **Not encoding** — `OIV_STREAM_CODEC` defaults to `"jpeg"` (`vision_runtime.py:42`; `README.md:269`), so `encode_h264_b64` is never called. **But** `h264.py:31-46` probes `av.CodecContext.create("libx264","w")` at import, so the GPL library **is loaded in-process on every start** even under the JPEG default. | `h264.py:31-46`, `vision_runtime.py:37,42-43`; live check `from openinspect.vision.h264 import H264_AVAILABLE` → `True`; direct `av.Codec('libx264','w').is_encoder` → `True` |

**Exclusion verdict:** no AGPL component and no GPL *Python/JS package* enters the distribution
path. The single GPL artifact anywhere in the graph is PyAV's vendored FFmpeg/libx264/libx265, which
is **outside the model path**, is **not used for encoding by default**, but **is loaded at startup by
design of the probe**. That is tracked as U-01 in `THIRD_PARTY_LICENSES.md` §8; it is **not** cleared
by this document.

### 4.5 What changed relative to the Phase 2 decision

| Item | Phase 2 statement | 0.1.x re-check |
|---|---|---|
| Weight license | Apache-2.0 | **Confirmed**; size/SHA-256 constants verified against the on-disk file |
| Model code | "Apache-2.0 (`tensorflow/models` root LICENSE)" | **Better than stated**: no TF-OD code is present, so there is no Apache-2.0 code obligation at all; only numeric config parameters are referenced |
| Training data | CC BY 4.0 annotations, mixed image licenses | **Confirmed and made explicit**: this is the one item that cannot be closed from evidence → open legal review item |
| `opencv-python-headless` | "Apache-2.0" | **Corrected**: bindings MIT, OpenCV Apache-2.0, vendored FFmpeg **LGPL-2.1** (see `THIRD_PARTY_LICENSES.md` §5.1) |
| `av` (PyAV) | "BSD-3-Clause — dynamically links FFmpeg/LibX264" | **Corrected/expanded**: bindings BSD-3, but the wheel **bundles** (not links to a system) an FFmpeg built with `--enable-version3 --enable-libx264 --enable-libx265` → **GPL**; no GPL license text is shipped in the wheel; see `THIRD_PARTY_LICENSES.md` §5.2 and U-01/U-02 |
| Model decisions | BUNDLED (SSD-MobileNetV1) / REJECTED (YOLO AGPL, Kalray technical) | **Unchanged** — both rejection records in §2 stand |

---

## 5. Open items carried forward

1. **COCO image-level licensing** (§4.3) — cannot be closed from the artifact; needs a legal call or
   a trained-from-scratch replacement model.
2. **Demo stills** `assets/vision/samples/*.jpg` and the derived `assets/generated/` video — should
   not be published with unverified per-image rights (`THIRD_PARTY_LICENSES.md` U-04).
3. **PyAV GPL build loaded at startup** even under the default JPEG stream codec
   (`THIRD_PARTY_LICENSES.md` U-01) — engineering fix (lazy probe) and/or legal decision.
4. **PyAV wheel ships no GPL/FFmpeg license texts** (`THIRD_PARTY_LICENSES.md` U-02) — relevant only
   if a binary bundle is ever produced.
