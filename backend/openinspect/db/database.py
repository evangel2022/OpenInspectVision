"""Connection management for the local SQLite store.

Design decisions (OIV-003 §P0-1):

* One file under the project data directory (``backend/data/openinspect.db`` by
  default, overridable with ``OIV_DATABASE_URL`` / ``OIV_DATA_DIR``). Never in a
  system directory, never in another project.
* WAL journal mode + ``synchronous=NORMAL`` + a 5 s busy timeout, so concurrent
  readers (the API) and writers (the vision worker persisting events) do not
  block each other and lock contention surfaces as a clear error.
* ``foreign_keys=ON`` so the relational integrity of tasks/events/runs is
  enforced by the database itself.
* Every write goes through :meth:`Database.transaction`, which commits or rolls
  back atomically and maps ``sqlite3`` errors to typed exceptions.
* All SQL in the repositories is parameterised (``?`` placeholders); no string
  interpolation of user input anywhere.

The connection is created per thread (``check_same_thread=False`` would allow
sharing, but per-thread connections avoid cross-thread transaction confusion and
are the recommended pattern for threaded servers such as uvicorn's threadpool).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    """Base error for persistence problems, safe to surface to the UI."""

    code = "database_error"


class DatabaseLockedError(DatabaseError):
    """Raised when SQLite cannot obtain the write lock within the timeout."""

    code = "database_locked"


class DatabaseUnavailableError(DatabaseError):
    """Raised when the database cannot be opened (path/permissions/corruption)."""

    code = "database_unavailable"


class MigrationError(DatabaseError):
    """Raised when a schema migration fails; the database is left unchanged."""

    code = "migration_failed"


class _Connections(threading.local):
    def __init__(self) -> None:
        self.conn: Optional[sqlite3.Connection] = None


class Database:
    """Owns the SQLite file, its pragmas and schema migrations."""

    def __init__(self, path: Path, migrations_module=None) -> None:
        self.path = Path(path)
        self._local = _Connections()
        self._init_lock = threading.Lock()
        self._initialised = False
        self._migrations = migrations_module
        # Every connection opened (per thread) is tracked so close() releases them all.
        self._all_connections: list[sqlite3.Connection] = []
        self._conn_lock = threading.Lock()

    # ------------------------------------------------------------------ setup
    def initialise(self) -> None:
        """Create the file if needed, apply pragmas and run pending migrations."""
        with self._init_lock:
            if self._initialised:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                conn = self._connect()
            except (OSError, sqlite3.Error) as exc:  # noqa: BLE001
                raise DatabaseUnavailableError(f"cannot open database at {self.path}: {exc}") from exc
            try:
                from . import migrations as default_migrations  # noqa: PLC0415

                module = self._migrations or default_migrations
                applied = module.apply_pending(conn)
                if applied:
                    logger.info("applied database migrations: %s", applied)
            except sqlite3.Error as exc:  # noqa: BLE001
                raise MigrationError(f"schema migration failed: {exc}") from exc
            finally:
                conn.close()
            self._initialised = True

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=5.0, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    @contextmanager
    def read_snapshot(self) -> Iterator[sqlite3.Connection]:
        """Consistent read view: begin a deferred transaction so a sequence of
        SELECTs (e.g. next-code + insert) sees one snapshot."""
        conn = self.connection
        try:
            conn.execute("BEGIN")
            yield conn
        finally:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:  # pragma: no cover - no transaction open
                pass

    def next_sequence(self, table: str, prefix: str) -> str:
        """Allocate the next ``PREFIX-0001`` code inside a write transaction.

        Called from inside :meth:`transaction`, so concurrent writers are
        serialised by SQLite's write lock and cannot mint the same code.

        Implementation note: the separator offset is bound as
        ``len(prefix) + 1`` (the position *after* ``PREFIX-``). ``MAX()`` over an
        empty set returns NULL — but callers wrap it in ``COALESCE`` because
        ``MAX()`` also returns 0 (not NULL) when rows exist but all values are
        NULL, so the value is normalised to 0 before adding one.
        """
        sql = (
            "SELECT COALESCE(MAX(CAST(SUBSTR(code, ?) AS INTEGER)), 0) AS n "
            f"FROM {table} WHERE code LIKE ?"
        )
        row = self.connection.execute(sql, (len(prefix) + 2, f"{prefix}-%")).fetchone()
        n = int(row[0] or 0) if row else 0
        width = 4 if prefix == "INS" else 5  # INS-0001 / EVT-00001
        return f"{prefix}-{max(n, 0) + 1:0{width}d}"

    @property
    def connection(self) -> sqlite3.Connection:
        """Thread-local connection with pragmas applied."""
        conn = self._local.conn
        if conn is None:
            try:
                conn = self._connect()
            except sqlite3.Error as exc:  # noqa: BLE001
                raise DatabaseUnavailableError(f"cannot connect to {self.path}: {exc}") from exc
            self._local.conn = conn
            with self._conn_lock:
                self._all_connections.append(conn)
        return conn

    def close(self) -> None:
        """Close every connection this Database opened (survives thread pools)."""
        with self._conn_lock:
            connections = list(self._all_connections)
            self._all_connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:  # pragma: no cover - already closed
                pass
        self._local.conn = None

    # ----------------------------------------------------------- transactions
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE ... COMMIT/ROLLBACK with typed error mapping."""
        conn = self.connection
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise DatabaseLockedError("the database is busy; retry shortly") from exc
            raise DatabaseError(f"cannot start transaction: {exc}") from exc
        try:
            yield conn
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            conn.execute("ROLLBACK")
            raise DatabaseError(f"constraint violation: {exc}") from exc
        except sqlite3.OperationalError as exc:
            conn.execute("ROLLBACK")
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise DatabaseLockedError("the database is busy; retry shortly") from exc
            raise DatabaseError(f"database error: {exc}") from exc
        except Exception:
            conn.execute("ROLLBACK")
            raise

    # -------------------------------------------------------------- queries
    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        try:
            return self.connection.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise DatabaseLockedError("the database is busy; retry shortly") from exc
            raise DatabaseError(f"query failed: {exc}") from exc

    def query_one(self, sql: str, params: tuple | dict = ()) -> Optional[sqlite3.Row]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: tuple | dict = ()) -> Any:
        row = self.query_one(sql, params)
        return None if row is None else row[0]

    def execute_safe(self, sql: str, params: tuple | dict = ()) -> int:
        """Execute a write statement inside a transaction; never interpolates values."""
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return cur.rowcount

    # ------------------------------------------------------------ diagnostics
    def health(self) -> dict[str, Any]:
        try:
            version = self.scalar("PRAGMA user_version")
            tables = [
                r[0]
                for r in self.query(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            journal = self.scalar("PRAGMA journal_mode")
            integrity = self.scalar("PRAGMA quick_check")
            return {
                "ok": bool(integrity == "ok"),
                "path": str(self.path),
                "journalMode": journal,
                "schemaVersion": int(version or 0),
                "tables": tables,
                "quickCheck": integrity,
                "sizeBytes": self.path.stat().st_size if self.path.is_file() else 0,
            }
        except DatabaseError as exc:
            return {"ok": False, "path": str(self.path), "error": str(exc), "code": exc.code}
