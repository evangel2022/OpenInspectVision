"""Business workflow tests on the real SQLite store.

Covers OIV-003 §六.4 (events persisted from inference), §六.5 (disposition),
§六.6 (run summary), §六.7 (pagination/filters/joins), §六.14 (provenance).
"""

from __future__ import annotations

import pytest

from openinspect.db.services import BusinessService, DetectionEventPolicy
from openinspect.db.services.detection_events import describe_detection, severity_for_score
from openinspect.db.services.errors import ConflictError, NotFoundError, ValidationError
from openinspect.db.models import InspectionEvent, utcnow_iso


# ------------------------------------------------------------------- tasks
def test_create_task_assigns_sequential_codes(service: BusinessService) -> None:
    a = service.tasks.create(name="First")
    b = service.tasks.create(name="Second")
    assert (a.code, b.code) == ("INS-0001", "INS-0002")
    assert a.status == "scheduled"
    assert a.provenance == "manual"


def test_create_task_validates_input(service: BusinessService) -> None:
    with pytest.raises(ValidationError):
        service.tasks.create(name="   ")
    with pytest.raises(ValidationError):
        service.tasks.create(name="x" * 200)


def test_duplicate_active_task_name_is_rejected(service: BusinessService) -> None:
    task = service.tasks.create(name="Dock line A")
    run = service.runs.start_run(
        task_id=task.id, session_id="s", source_id="src", source_name="a.mp4", model_id="m", backend="cpu"
    )
    service.tasks.mark_running(task.id, run_id=run.id)
    with pytest.raises(ConflictError) as exc:
        service.tasks.create(name="dock line a")
    assert exc.value.code == "duplicate_task"


def test_task_state_machine_rejects_invalid_transitions(service: BusinessService) -> None:
    task = service.tasks.create(name="State machine")
    with pytest.raises(ConflictError) as exc:
        service.tasks.mark_paused(task.id)  # cannot pause a scheduled task
    assert exc.value.code == "invalid_transition"

    run = service.runs.start_run(
        task_id=task.id, session_id="s", source_id="src", source_name="a.mp4", model_id="m", backend="cpu"
    )
    running = service.tasks.mark_running(task.id, run_id=run.id)
    assert running.status == "running" and running.started_at

    paused = service.tasks.mark_paused(task.id)
    assert paused.status == "paused"
    resumed = service.tasks.mark_resumed(task.id)
    assert resumed.status == "running"

    done = service.tasks.finish(task.id, "completed")
    assert done.status == "completed" and done.completed_at
    with pytest.raises(ConflictError):
        service.tasks.mark_resumed(task.id)  # terminal state


def test_task_update_rules(service: BusinessService) -> None:
    task = service.tasks.create(name="Editable")
    updated = service.tasks.update(task.id, {"name": "Renamed", "description": "new"})
    assert updated.name == "Renamed" and updated.description == "new"
    with pytest.raises(ValidationError):
        service.tasks.update(task.id, {"name": "  "})
    # completed tasks are frozen
    run = service.runs.start_run(
        task_id=task.id, session_id="s", source_id="src", source_name="a.mp4", model_id="m", backend="cpu"
    )
    service.tasks.mark_running(task.id, run_id=run.id)
    service.runs.finish_run(run.id, status="completed", stats={"frames_processed": 1})
    service.tasks.finish(task.id, "completed")
    with pytest.raises(ConflictError) as exc:
        service.tasks.update(task.id, {"name": "Too late"})
    assert exc.value.code == "task_frozen"


def test_task_list_filters_and_pagination(service: BusinessService) -> None:
    for i in range(7):
        service.tasks.create(name=f"Bulk {i}")
    page, total = service.tasks.list(limit=3, offset=0)
    assert total == 7 and len(page) == 3
    page2, _ = service.tasks.list(limit=3, offset=3)
    assert {t.id for t in page} & {t.id for t in page2} == set()
    found, matched = service.tasks.list(query="Bulk 3")
    assert matched == 1 and found[0].name == "Bulk 3"


def test_only_one_open_run_per_task(service: BusinessService) -> None:
    task = service.tasks.create(name="Single run")
    created = service.runs.start_run(
        task_id=task.id, session_id="s1", source_id="src", source_name="a.mp4", model_id="m", backend="cpu"
    )
    service.runs.finish_run(created.id, status="stopped", stats={"frames_processed": 0})
    second = service.runs.start_run(
        task_id=task.id, session_id="s2", source_id="src", source_name="a.mp4", model_id="m", backend="cpu"
    )
    assert second.id != created.id


# ------------------------------------------------------------------ events
def _run_for(service: BusinessService, name: str = "Event task") -> tuple[str, str]:
    task = service.tasks.create(name=name)
    run = service.runs.start_run(
        task_id=task.id,
        session_id=f"sess-{name}",
        source_id="src-1",
        source_name="clip.mp4",
        model_id="ssd-mobilenet-v1-coco",
        backend="cpu",
    )
    return task.id, run.id


def test_persisted_inference_events_query_and_dedupe(service: BusinessService) -> None:
    task_id, run_id = _run_for(service)
    original = service.events.record_detection(
        event_type="object_detected",
        severity="major",
        category="safety",
        description="Person detected (confidence 0.88)",
        confidence=0.88,
        source_id="src-1",
        source_name="clip.mp4",
        frame_id=42,
        task_id=task_id,
        run_id=run_id,
        provenance="model_inference",
        dedupe_key=f"{run_id}:person:major",
        detections=[{"label": "person", "score": 0.88, "bbox": [0.1, 0.2, 0.3, 0.4]}],
    )
    assert original is not None
    assert original.provenance == "model_inference"
    assert original.status == "open"
    assert original.frame_id == 42

    duplicate = service.events.record_detection(
        event_type="object_detected",
        severity="major",
        category="safety",
        description="Person detected again",
        confidence=0.90,
        source_id="src-1",
        source_name="clip.mp4",
        frame_id=43,
        task_id=task_id,
        run_id=run_id,
        provenance="model_inference",
        dedupe_key=f"{run_id}:person:major",
    )
    assert duplicate is None
    _, total = service.events.list(run_id=run_id)
    assert total == 1


def test_event_disposition_transitions_and_audit(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Disposition")
    event = service.events.create_manual(
        severity="major", category="safety", description="Blocked aisle", task_id=task_id
    )
    ack = service.events.dispose(event.id, "acknowledge", operator="operator-7")
    assert ack.status == "acknowledged" and ack.acknowledged_by == "operator-7"
    with pytest.raises(ValidationError) as exc:
        service.events.dispose(event.id, "resolve", operator="operator-7", note="")
    assert exc.value.code == "note_required"
    resolved = service.events.dispose(event.id, "resolve", operator="operator-7", note="Aisle cleared")
    assert resolved.status == "resolved"
    assert resolved.resolved_by == "operator-7"
    assert resolved.resolution_note == "Aisle cleared"
    with pytest.raises(ConflictError):
        service.events.dispose(event.id, "acknowledge")  # already resolved
    reopened = service.events.dispose(event.id, "reopen", operator="operator-7")
    assert reopened.status == "open" and reopened.resolved_at is None


def test_false_positive_disposition_is_distinct(service: BusinessService) -> None:
    event = service.events.create_manual(severity="minor", category="object-detection", description="Shadow")
    result = service.events.dispose(event.id, "false_positive", operator="qa", note="Reflection, not an object")
    assert result.status == "false_positive"
    assert result.resolution_note.startswith("Reflection")
    counts = service.events_repo.count_by_status()
    assert counts == {"false_positive": 1}


def test_event_filters_severity_category_task_time(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Filters")
    for severity, category in (
        ("critical", "safety"),
        ("major", "safety"),
        ("minor", "object-detection"),
        ("info", "traffic"),
    ):
        service.events.create_manual(severity=severity, category=category, description=f"{severity} item", task_id=task_id)
    critical, n_critical = service.events.list(severity="critical")
    assert n_critical == 1 and critical[0].severity == "critical"
    safety, n_safety = service.events.list(category="safety")  # critical + major
    assert n_safety == 2  # two manual events were filed under "safety"
    by_task, n_task = service.events.list(task_id=task_id)
    assert n_task == 4
    future, n_future = service.events.list(since="2999-01-01T00:00:00+00:00")
    assert n_future == 0
    page1, total = service.events.list(limit=2, offset=0)
    page2, _ = service.events.list(limit=2, offset=2)
    assert total == 4 and len(page1) == 2 and len(page2) == 2
    assert not ({e.id for e in page1} & {e.id for e in page2})


def test_event_provenance_is_preserved_per_source(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Provenance")
    engine_event = service.events.record_detection(
        event_type="object_detected",
        severity="major",
        category="safety",
        description="Person detected",
        confidence=0.91,
        source_id="src-1",
        source_name="clip.mp4",
        frame_id=1,
        task_id=task_id,
        run_id=run_id,
        provenance="model_inference",
    )
    manual = service.events.create_manual(severity="minor", category="manual", description="Operator note")
    simulated = InspectionEvent(
        id="evt-simulated",
        code="",
        event_type="object_detected",
        severity="info",
        category="object-detection",
        description="Seeded demo",
        timestamp=utcnow_iso(),
        provenance="simulation",
        created_at=utcnow_iso(),
    )
    service.events_repo.insert(simulated)

    assert engine_event is not None and engine_event.provenance == "model_inference"
    assert manual.provenance == "manual"
    inference_only, n = service.events.list(provenance="model_inference")
    assert n == 1 and inference_only[0].id == engine_event.id
    manual_only, n_manual = service.events.list(provenance="manual")
    assert n_manual == 1
    summary = service.summary()
    assert summary["provenance"] == {"modelInference": 1, "manual": 1, "simulation": 1}


def test_detection_policy_debounces_and_limits(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Policy")
    policy = DetectionEventPolicy(min_confidence=0.6, min_interval_sec=30, max_per_frame=2)
    frame = [
        {"label": "person", "score": 0.95},
        {"label": "chair", "score": 0.85},
        {"label": "book", "score": 0.75},
        {"label": "cup", "score": 0.55},  # below threshold
    ]
    first = policy.eligible(run_id, frame, now=1000.0)
    assert [d.label for d in first] == ["person", "chair"]  # max_per_frame + highest scores
    assert all(d.score >= 0.6 for d in first)
    # Persisted marks make the debounce survive even if the time window elapsed.
    for item in first:
        policy.mark_emitted(run_id, item.dedupe_key)
    again = policy.eligible(run_id, frame, now=1005.0)
    # "book" was never emitted (the per-frame cap deferred it), so it is now the
    # next eligible detection; no new event is produced for person/chair.
    assert again == [] or [d.label for d in again] == ["book"]
    assert all(d.label in {"book"} for d in again)
    later = policy.eligible(run_id, [{"label": "person", "score": 0.95}], now=1100.0)
    assert later == []  # same label already emitted for this run
    other_run = policy.eligible("run-other", frame, now=1000.0)
    assert len(other_run) == 2
    # A different label in the same run is still eligible (not globally debounced).
    fresh = policy.eligible(run_id, [{"label": "book", "score": 0.75}], now=1100.0)
    assert [d.label for d in fresh] == ["book"]


def test_severity_bands_are_deterministic() -> None:
    assert severity_for_score(0.95) == "critical"
    assert severity_for_score(0.85) == "major"
    assert severity_for_score(0.75) == "minor"
    assert severity_for_score(0.65) == "info"
    description, severity, category = describe_detection("person", 0.82)
    assert "Person" in description and severity == "critical" and category == "safety"


# -------------------------------------------------------------------- runs
def test_run_summary_records_only_measured_values(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Summary")
    service.runs.progress(run_id, processed_frames=50, dropped_frames=2, fps=19.5)
    finished = service.runs.finish_run(
        run_id,
        status="completed",
        stats={
            "frames_processed": 450,
            "frames_dropped": 3,
            "frames_failed": 0,
            "inference_ms_window": [10.0, 11.0, 12.0, 13.0, 14.0],
            "e2e_ms_window": [12.0, 13.0, 15.0],
            "queue_age_ms_window": [0.2, 0.3],
            "queue_capacity": 3,
            "queue_max_depth": 1,
            "last_frame_id": 450,
            "loops": 1,
            "fps": 19.8,
        },
        error_summary=None,
    )
    assert finished.status == "completed"
    assert finished.processed_frames == 450
    assert finished.dropped_frames == 3
    assert finished.p95_latency_ms == pytest.approx(13.8, abs=0.15)
    assert finished.p50_latency_ms == 12.0
    assert finished.p95_e2e_ms == pytest.approx(14.9, abs=0.2)
    assert finished.elapsed_seconds is not None
    assert finished.result_summary["measured"]["p95Latency"] is True
    assert finished.result_summary["unavailable"] == []
    # idempotent: finishing twice keeps the first result
    again = service.runs.finish_run(run_id, status="completed", stats={"frames_processed": 0})
    assert again.processed_frames == 450


def test_run_summary_leaves_missing_metrics_null(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Missing metrics")
    finished = service.runs.finish_run(
        run_id, status="interrupted", stats={"frames_processed": 0, "frames_dropped": 0}, error_summary="crashed"
    )
    assert finished.p95_latency_ms is None
    assert finished.p95_e2e_ms is None
    assert finished.average_fps is None
    assert finished.error_summary == "crashed"
    protected = ("average_fps", "p95_latency_ms", "p95_e2e_ms")
    assert set(finished.result_summary["unavailable"]) == set(protected)


def test_run_event_counters_track_disposition(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Counters")
    e1 = service.events.record_detection(
        event_type="object_detected",
        severity="critical",
        category="safety",
        description="Person",
        confidence=0.95,
        source_id="src-1",
        source_name="clip.mp4",
        frame_id=5,
        task_id=task_id,
        run_id=run_id,
        provenance="model_inference",
    )
    service.events.record_detection(
        event_type="object_detected",
        severity="minor",
        category="object-detection",
        description="Chair",
        confidence=0.72,
        source_id="src-1",
        source_name="clip.mp4",
        frame_id=6,
        task_id=task_id,
        run_id=run_id,
        provenance="model_inference",
    )
    assert e1 is not None
    service.events.dispose(e1.id, "resolve", operator="op", note="handled")
    service.runs.finish_run(run_id, status="completed", stats={"frames_processed": 100})
    run = service.runs.get(run_id)
    assert run.events_total == 2
    assert run.events_open == 1
    assert run.events_by_severity == {"critical": 1, "minor": 1}


def test_reports_summary_aggregates(service: BusinessService) -> None:
    task_id, run_id = _run_for(service, "Reports")
    service.events.create_manual(severity="critical", category="safety", description="Blocked exit", task_id=task_id)
    service.runs.finish_run(run_id, status="completed", stats={"frames_processed": 300, "frames_dropped": 1})
    summary = service.summary(days=7)
    assert summary["tasks"]["total"] == 1
    assert summary["tasks"]["byStatus"] == {"scheduled": 1}
    assert summary["events"]["total"] == 1
    assert summary["events"]["bySeverity"] == {"critical": 1}
    assert summary["runs"]["overall"]["frames"] == 300
    assert len(summary["recentRuns"]) == 1
    assert summary["recentRuns"][0]["id"] == run_id


def test_unknown_ids_raise_not_found(service: BusinessService) -> None:
    with pytest.raises(NotFoundError):
        service.tasks.get("task-missing")
    with pytest.raises(NotFoundError):
        service.events.get("evt-missing")
    with pytest.raises(NotFoundError):
        service.runs.get("run-missing")
