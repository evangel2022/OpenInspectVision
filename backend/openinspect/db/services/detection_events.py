"""Detection → inspection-event policy.

Only *business-relevant* detections become persisted inspection events — never
every frame (OIV-003 §P0-4). The policy is deliberately conservative and
explainable:

* Only engines executing a model (``provenance == model_inference``) feed events;
  simulation / manual data is separate.
* A detection is eligible when ``score >= min_confidence`` (default 0.60).
* Severity is derived from the confidence band:
    >= 0.90 critical, >= 0.80 major, >= 0.70 minor, otherwise info.
* Debounce: per (run, label) at most one event per ``min_interval_sec``
  (default 30 s), and a ``dedupe_key`` (run+label+severity) prevents the same
  finding being stored twice for the same run.
* At most ``max_per_frame`` events are emitted per frame (highest scores first).

Everything here is real inference output; the text is derived from the model's
own class label and measured score, never invented.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterable

from ..models import EventSeverity

SEVERE_LABELS = {
    "person": ("Person detected", "critical"),
}
HAZARD_LABELS = {
    "fire hydrant": ("Fire hydrant spotted", "major"),
    "stop sign": ("Stop sign detected", "major"),
}
VEHICLE_LABELS = {"car", "truck", "bus", "motorcycle", "bicycle", "train", "boat", "airplane"}


def severity_for_score(score: float) -> EventSeverity:
    if score >= 0.90:
        return "critical"
    if score >= 0.80:
        return "major"
    if score >= 0.70:
        return "minor"
    return "info"


def describe_detection(label: str, score: float) -> tuple[str, EventSeverity, str]:
    """(description, severity, category) for a detected class."""
    base_severity = severity_for_score(score)
    if label in SEVERE_LABELS:
        text, floor = SEVERE_LABELS[label]
        return f"{text} (confidence {score:.2f})", _max_severity(base_severity, floor), "safety"
    if label in HAZARD_LABELS:
        text, floor = HAZARD_LABELS[label]
        return f"{text} (confidence {score:.2f})", _max_severity(base_severity, floor), "safety"
    if label in VEHICLE_LABELS:
        return f"Vehicle '{label}' detected (confidence {score:.2f})", base_severity, "traffic"
    return f"Object '{label}' detected (confidence {score:.2f})", base_severity, "object-detection"


_ORDER = {"info": 0, "minor": 1, "major": 2, "critical": 3}


def _max_severity(a: str, b: str) -> EventSeverity:
    return a if _ORDER[a] >= _ORDER[b] else b  # type: ignore[return-value]


@dataclass
class EligibleDetection:
    label: str
    score: float
    description: str
    severity: EventSeverity
    category: str
    dedupe_key: str


class DetectionEventPolicy:
    def __init__(self, *, min_confidence: float = 0.60, min_interval_sec: float = 30.0, max_per_frame: int = 2) -> None:
        self.min_confidence = min_confidence
        self.min_interval_sec = min_interval_sec
        self.max_per_frame = max_per_frame
        self._last_seen: dict[tuple[str, str], float] = {}
        self._emitted_keys: set[tuple[str, str]] = set()

    def reset(self) -> None:
        self._last_seen.clear()
        self._emitted_keys.clear()

    def eligible(self, run_id: str, detections: Iterable[dict], *, now: float | None = None) -> list[EligibleDetection]:
        """Filter this frame's detections down to events worth persisting.

        At most ``max_per_frame`` events are returned, chosen from the
        *eligible* (above threshold, not yet emitted, outside the debounce
        window) detections in descending score order.
        """
        ts = now if now is not None else time.time()
        candidates = [d for d in detections if float(d.get("score", 0.0)) >= self.min_confidence]
        candidates.sort(key=lambda d: float(d.get("score", 0.0)), reverse=True)
        out: list[EligibleDetection] = []
        for det in candidates:
            if len(out) >= self.max_per_frame:
                break
            label = str(det.get("label", "object"))
            score = float(det.get("score", 0.0))
            description, severity, category = describe_detection(label, score)
            dedupe = f"{run_id}:{label}:{severity}"
            if self._is_emitted(run_id, label) or (run_id, dedupe) in self._emitted_keys:
                continue  # one event per label per run (dedupe key mirrors the DB index)
            last = self._last_seen.get((run_id, label))
            if last is not None and ts - last < self.min_interval_sec:
                continue  # debounce window still open for this label
            self._last_seen[(run_id, label)] = ts
            out.append(
                EligibleDetection(
                    label=label,
                    score=score,
                    description=description,
                    severity=severity,
                    category=category,
                    dedupe_key=dedupe,
                )
            )
        return out

    def _is_emitted(self, run_id: str, label: str) -> bool:
        """True when any event for this run+label was already emitted (any severity band)."""
        return any(key[0] == run_id and f":{label}:" in key[1] for key in self._emitted_keys)

    def mark_emitted(self, run_id: str, dedupe_key: str) -> None:
        """Record a key that was actually persisted for this run."""
        self._emitted_keys.add((run_id, dedupe_key))

    def forget_run(self, run_id: str) -> None:
        for key in [k for k in self._last_seen if k[0] == run_id]:
            self._last_seen.pop(key, None)
        self._emitted_keys = {k for k in self._emitted_keys if k[0] != run_id}
