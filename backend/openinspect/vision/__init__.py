"""Vision engine — data plane for OpenInspect Vision.

Contract with the control plane (FastAPI) and the UI:

* Only *real* execution results are emitted with provenance ``model_inference``.
* Nothing in this package fabricates detections: if no model produces boxes,
  the frame carries an empty detection list.
* Metrics are measured with ``time.perf_counter_ns`` inside the producing
  process; no metric is estimated or synthesised.
"""

__all__ = [
    "types",
    "providers",
    "loader",
    "engine",
    "detectors",
    "sources",
    "pipeline",
]
