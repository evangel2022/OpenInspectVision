# Model weights

This directory holds the model weights at runtime. **Weights are not committed to
the repository** — they are fetched by `scripts/fetch_models.py`, which verifies
the SHA-256 of the reviewed artifact before accepting it.

```powershell
backend\.venv\Scripts\python.exe scripts\fetch_models.py          # download + verify
backend\.venv\Scripts\python.exe scripts\fetch_models.py --check  # verify only
```

## Bundled model

| Field | Value |
|---|---|
| id | `ssd-mobilenet-v1-coco` |
| file | `ssd_mobilenet_v1.onnx` |
| task | object detection (COCO, 90 classes incl. background) |
| licence | **Apache-2.0** (weights and model code) |
| size | 29,461,455 bytes |
| SHA-256 | `b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058` |
| source | https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12 |
| original architecture | TensorFlow Object Detection API SSD MobileNetV1 |
| input | 300×300, NHWC, `uint8`, dynamic batch |
| outputs | `detection_boxes`, `detection_scores`, `detection_classes`, `num_detections` |

Full audit (including the models that were rejected — YOLO/Ultralytics is
AGPL-3.0 and therefore not acceptable for this MIT project): see
[`../MODEL_LICENSES.md`](../MODEL_LICENSES.md).

## Using your own export

Drop a TensorFlow-Object-Detection-style SSD/SSDLite ONNX export in as
`backend/models/user_ssd.onnx`, register it in
`backend/openinspect/vision/catalog.py`, then run
`POST /api/v1/models/registry/verify`.

The registry only reports a model as usable when the file exists, its SHA-256
matches the registered value, it decodes as an ONNX graph **and** its licence has
been reviewed. A user-supplied file is reported as `unlicensed` until its licence
is recorded in the catalog — that is deliberate: the product must never present
an unreviewed model as available.

## What must not be committed

`backend/models/*.onnx` is git-ignored, together with `*.part` and any
YOLO/Ultralytics artefacts. If a model's weights cannot be redistributed, ship
the fetch script and the hash instead of the file.
