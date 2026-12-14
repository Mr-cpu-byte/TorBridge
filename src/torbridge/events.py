"""Persistent, privacy-conscious research run events."""
from __future__ import annotations

import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

RUN_STATUSES = frozenset({"queued", "running", "paused", "completed", "partial", "failed", "cancelled"})
CONTROL_ACTIONS = frozenset({"pause", "resume", "cancel"})
RUN_TRANSITIONS = {
    "queued": frozenset({"running", "failed", "cancelled"}),
    "running": frozenset({"paused", "completed", "partial", "failed", "cancelled"}),
    "paused": frozenset({"running", "completed", "partial", "failed", "cancelled"}),
    "completed": frozenset(),
    "partial": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}
MAX_EVENTS_PER_READ = 500
MAX_PREVIEW_CHARS = 300
_SECRET_RE = re.compile(
    r"(?i)\b(token|access_token|refresh_token|api[_-]?key|secret|password|authorization|auth|session|cookie)\b([=:])([^&\s#]+)"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")


_SECRET_NAME_RE = re.compile(
    r"(?i)(token|access_token|refresh_token|api[_-]?key|secret|password|authorization|auth|session|cookie)"
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _redact(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = _BEARER_RE.sub("Bearer [REDACTED]", value)
    value = _SECRET_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", value)
    return value[:limit]


def _redact_url(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    try:
        parts = urlsplit(value)
        query = [
            (key, "[REDACTED]" if _SECRET_NAME_RE.search(key) else item)
            for key, item in parse_qsl(parts.query, keep_blank_values=True)
        ]
        fragment = parts.fragment
        decoded_fragment = unquote(fragment)
        fragment_pairs = parse_qsl(decoded_fragment, keep_blank_values=True)
        if any(_SECRET_NAME_RE.search(key) for key, _ in fragment_pairs):
            fragment = urlencode([
                (key, "[REDACTED]" if _SECRET_NAME_RE.search(key) else item)
                for key, item in fragment_pairs
            ], doseq=True)
        sanitized = urlunsplit(
            parts._replace(query=urlencode(query, doseq=True), fragment=fragment)
        )
    except ValueError:
        return _redact(value, limit)
    return _redact(sanitized, limit)


class ResearchEventStore:
    """SQLite-backed run metadata and append-only event history."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS research_runs (
                    run_id TEXT PRIMARY KEY,
                    client_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error_code TEXT
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS research_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES research_runs(run_id) ON DELETE CASCADE,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    tool TEXT,
                    query TEXT,
                    url TEXT,
                    status TEXT,
                    duration_ms INTEGER,
                    byte_count INTEGER,
                    title TEXT,
                    preview TEXT,
                    error_code TEXT
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS research_control_requests (
                    request_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES research_runs(run_id) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error_code TEXT
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_control_requests_status_created ON research_control_requests(status, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_research_events_run_event ON research_events(run_id, event_id)"
            )

    def create_run(self, client_id: str | None = None) -> str:
        run_id = uuid.uuid4().hex
        timestamp = _now()
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO research_runs(run_id, client_id, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (run_id, _redact(client_id, 120), "queued", timestamp, timestamp),
            )
            connection.execute(
                "INSERT INTO research_events(run_id, timestamp, event_type, status) VALUES (?, ?, ?, ?)",
                (run_id, timestamp, "run_created", "queued"),
            )
        return run_id

    def append_event(
        self,
        run_id: str,
        event_type: str,
        *,
        tool: str | None = None,
        query: str | None = None,
        url: str | None = None,
        status: str | None = None,
        duration_ms: int | None = None,
        byte_count: int | None = None,
        title: str | None = None,
        preview: str | None = None,
        error_code: str | None = None,
    ) -> int:
        if not isinstance(event_type, str) or not event_type.strip() or len(event_type) > 80:
            raise ValueError("event_type must contain 1 to 80 characters")
        if duration_ms is not None and duration_ms < 0:
            raise ValueError("duration_ms cannot be negative")
        if byte_count is not None and byte_count < 0:
            raise ValueError("byte_count cannot be negative")
        timestamp = _now()
        with self._connection() as connection:
            exists = connection.execute("SELECT 1 FROM research_runs WHERE run_id = ?", (run_id,)).fetchone()
            if exists is None:
                raise ValueError("Unknown research run")
            cursor = connection.execute(
                """INSERT INTO research_events(
                    run_id, timestamp, event_type, tool, query, url, status,
                    duration_ms, byte_count, title, preview, error_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id, timestamp, event_type.strip(), _redact(tool, 80),
                    _redact(query, 1000), _redact_url(url, 2048), _redact(status, 80),
                    duration_ms, byte_count, _redact(title, 200),
                    _redact(preview, MAX_PREVIEW_CHARS), _redact(error_code, 100),
                ),
            )
            connection.execute("UPDATE research_runs SET updated_at = ? WHERE run_id = ?", (timestamp, run_id))
            return int(cursor.lastrowid)

    def set_run_status(self, run_id: str, status: str, *, error_code: str | None = None) -> None:
        if status not in RUN_STATUSES:
            raise ValueError("Invalid research run status")
        timestamp = _now()
        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown research run")
            current = row["status"]
            if current == status:
                return
            if status not in RUN_TRANSITIONS.get(current, frozenset()):
                raise ValueError(f"Invalid research run transition: {current} -> {status}")
            connection.execute(
                "UPDATE research_runs SET status = ?, updated_at = ?, error_code = ? WHERE run_id = ?",
                (status, timestamp, _redact(error_code, 100), run_id),
            )
            connection.execute(
                "INSERT INTO research_events(run_id, timestamp, event_type, status, error_code) VALUES (?, ?, ?, ?, ?)",
                (run_id, timestamp, "run_status_changed", status, _redact(error_code, 100)),
            )

    def recover_interrupted_runs(self, run_ids: Sequence[str]) -> list[str]:
        """Mark only explicitly selected runs as interrupted.

        Recovery is deliberately scoped: this database may be shared by multiple
        live MCP processes, so a process must never mark every active run as stale.
        The caller must establish exclusive ownership of the supplied run IDs.
        """
        selected = tuple(dict.fromkeys(run_ids))
        if not selected:
            return []
        timestamp = _now()
        interrupted: list[str] = []
        placeholders = ",".join("?" for _ in selected)
        with self._connection() as connection:
            rows = connection.execute(
                f"""SELECT run_id FROM research_runs
                    WHERE status IN ('queued', 'running', 'paused')
                      AND run_id IN ({placeholders})""",
                selected,
            ).fetchall()
            for row in rows:
                run_id = row["run_id"]
                cursor = connection.execute(
                    """UPDATE research_runs SET status = ?, updated_at = ?, error_code = ?
                       WHERE run_id = ? AND status IN ('queued', 'running', 'paused')""",
                    ("failed", timestamp, "process_interrupted", run_id),
                )
                if cursor.rowcount == 1:
                    connection.execute(
                        """INSERT INTO research_events(
                            run_id, timestamp, event_type, status, error_code
                        ) VALUES (?, ?, ?, ?, ?)""",
                        (run_id, timestamp, "research_interrupted", "failed", "process_interrupted"),
                    )
                    interrupted.append(run_id)
        return interrupted
    def list_recent_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM research_runs ORDER BY updated_at DESC, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def queue_control_request(self, run_id: str, action: str) -> str:
        allowed_statuses = {
            "pause": {"running"},
            "resume": {"paused"},
            "cancel": {"queued", "running", "paused"},
        }
        if action not in CONTROL_ACTIONS:
            raise ValueError("Unsupported research control action")
        timestamp = _now()
        request_id = uuid.uuid4().hex
        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown research run")
            if row["status"] not in allowed_statuses[action]:
                raise ValueError("Control action is not valid for the current run status")
            connection.execute(
                """INSERT INTO research_control_requests(
                    request_id, run_id, action, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)""",
                (request_id, run_id, action, "pending", timestamp, timestamp),
            )
        return request_id

    def claim_control_requests(
        self, limit: int = 20, *, run_ids: Sequence[str] | None = None
    ) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50")
        if run_ids is not None and not run_ids:
            return []
        claimed: list[dict[str, Any]] = []
        timestamp = _now()
        with self._connection() as connection:
            if run_ids is None:
                rows = connection.execute(
                    """SELECT * FROM research_control_requests
                       WHERE status = 'pending' ORDER BY created_at ASC LIMIT ?""",
                    (limit,),
                ).fetchall()
            else:
                placeholders = ",".join("?" for _ in run_ids)
                rows = connection.execute(
                    f"""SELECT * FROM research_control_requests
                        WHERE status = 'pending' AND run_id IN ({placeholders})
                        ORDER BY created_at ASC LIMIT ?""",
                    (*run_ids, limit),
                ).fetchall()
            for row in rows:
                cursor = connection.execute(
                    """UPDATE research_control_requests
                       SET status = 'processing', updated_at = ?
                       WHERE request_id = ? AND status = 'pending'""",
                    (timestamp, row["request_id"]),
                )
                if cursor.rowcount:
                    item = dict(row)
                    item["status"] = "processing"
                    item["updated_at"] = timestamp
                    claimed.append(item)
        return claimed

    def complete_control_request(
        self,
        request_id: str,
        *,
        status: str,
        error_code: str | None = None,
    ) -> None:
        if status not in {"completed", "failed"}:
            raise ValueError("Control request status must be completed or failed")
        timestamp = _now()
        with self._connection() as connection:
            cursor = connection.execute(
                """UPDATE research_control_requests
                   SET status = ?, updated_at = ?, error_code = ?
                   WHERE request_id = ? AND status = 'processing'""",
                (status, timestamp, _redact(error_code, 100), request_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("Unknown or unclaimed control request")

    def fail_unfinished_control_requests(
        self,
        run_ids: Sequence[str],
        *,
        error_code: str,
    ) -> int:
        """Fail queued/claimed controls only for runs owned by a shutting-down service."""
        selected = tuple(dict.fromkeys(run_ids))
        if not selected:
            return 0
        placeholders = ",".join("?" for _ in selected)
        timestamp = _now()
        with self._connection() as connection:
            cursor = connection.execute(
                f"""UPDATE research_control_requests
                    SET status = 'failed', updated_at = ?, error_code = ?
                    WHERE run_id IN ({placeholders})
                      AND status IN ('pending', 'processing')""",
                (timestamp, _redact(error_code, 100), *selected),
            )
            return cursor.rowcount

    def has_pending_control_requests(self, *, run_ids: Sequence[str] | None = None) -> bool:
        if run_ids is not None and not run_ids:
            return False
        with self._connection() as connection:
            if run_ids is None:
                row = connection.execute(
                    "SELECT 1 FROM research_control_requests WHERE status = 'pending' LIMIT 1"
                ).fetchone()
            else:
                placeholders = ",".join("?" for _ in run_ids)
                row = connection.execute(
                    f"""SELECT 1 FROM research_control_requests
                        WHERE status = 'pending' AND run_id IN ({placeholders}) LIMIT 1""",
                    tuple(run_ids),
                ).fetchone()
            return row is not None

    def get_control_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM research_control_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM research_runs WHERE run_id = ?", (run_id,)).fetchone()
            return dict(row) if row is not None else None

    def get_events(self, run_id: str, after_event_id: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        if not isinstance(after_event_id, int) or after_event_id < 0:
            raise ValueError("after_event_id must be a non-negative integer")
        if not isinstance(limit, int) or not 1 <= limit <= MAX_EVENTS_PER_READ:
            raise ValueError(f"limit must be between 1 and {MAX_EVENTS_PER_READ}")
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT * FROM research_events
                   WHERE run_id = ? AND event_id > ? ORDER BY event_id ASC LIMIT ?""",
                (run_id, after_event_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]
