"""Task action serialization (Phase 4, OIV-004 P0-1).

The stop path must be safe under:

* repeated calls (the second call returns the same, stable outcome),
* concurrent calls from different request threads,
* a call that races with the pipeline finishing on its own (EOF),
* a call after a service restart (the run was already marked ``interrupted``).

A per-task lock plus a "finalised" flag makes the whole stop sequence
(read state → finalise run → stop engine → finish task) atomic with respect to
other operators, so no interleaving can zero a measured summary or move a
terminal task back to an active status.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)


class TaskActionLocks:
    """Keyed re-entrant locks with reference counting (no unbounded growth)."""

    def __init__(self) -> None:
        self._locks: dict[str, tuple[threading.RLock, int]] = {}
        self._guard = threading.Lock()

    def acquire(self, key: str) -> threading.RLock:
        with self._guard:
            lock, refs = self._locks.get(key, (threading.RLock(), 0))
            self._locks[key] = (lock, refs + 1)
        return lock

    def release(self, key: str) -> None:
        with self._guard:
            entry = self._locks.get(key)
            if entry is None:
                return
            lock, refs = entry
            if refs <= 1:
                self._locks.pop(key, None)
            else:
                self._locks[key] = (lock, refs - 1)

    def __call__(self, key: str) -> "_LockScope":
        return _LockScope(self, key)


class _LockScope:
    def __init__(self, locks: TaskActionLocks, key: str) -> None:
        self._locks = locks
        self._key = key
        self._lock: threading.RLock | None = None

    def __enter__(self) -> threading.RLock:
        self._lock = self._locks.acquire(self._key)
        self._lock.acquire()
        return self._lock

    def __exit__(self, *exc: Any) -> None:
        assert self._lock is not None
        try:
            self._lock.release()
        finally:
            self._locks.release(self._key)


def run_once(fn: Callable[[], Any], default: Any = None) -> Any:
    """Execute a finalisation step, swallowing duplicates (never raises)."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 - idempotency must not fail the response
        logger.debug("idempotent step failed", exc_info=True)
        return default
