"""SQLite-backed run and approval lifecycle for TorBridge research actions."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .research_models import (
    Approval, ApprovalState, ResearchAction, ResearchMode, ResearchRun, RunState,
)
from .research_policy import PolicyDecision, evaluate_action


_ALLOWED_TRANSITIONS = {
    RunState.CREATED: {RunState.AWAITING_APPROVAL, RunState.RUNNING, RunState.CANCELLED, RunState.FAILED},
    RunState.AWAITING_APPROVAL: {RunState.RUNNING, RunState.PAUSED, RunState.CANCELLING, RunState.CANCELLED, RunState.FAILED},
    RunState.RUNNING: {RunState.AWAITING_APPROVAL, RunState.PAUSED, RunState.CANCELLING, RunState.COMPLETED, RunState.FAILED},
    RunState.PAUSED: {RunState.RUNNING, RunState.AWAITING_APPROVAL, RunState.CANCELLING, RunState.CANCELLED, RunState.FAILED},
    RunState.CANCELLING: {RunState.CANCELLED, RunState.FAILED},
    RunState.CANCELLED: set(),
    RunState.COMPLETED: set(),
    RunState.FAILED: set(),
}


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Stored timestamps must be timezone-aware")
    return parsed.astimezone(timezone.utc)


class ResearchStore:
    """Owns durable run state and single-use approvals.

    Each operation uses its own SQLite connection. Authorization and approval
    consumption share one BEGIN IMMEDIATE transaction, preventing concurrent
    callers from successfully consuming the same approval twice.
    """

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        if self.database == ":memory:":
            raise ValueError("ResearchStore requires a file-backed database for durable state")
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_runs (
                    run_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    scope_hosts TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS research_approvals (
                    approval_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
                    action_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    method TEXT NOT NULL,
                    max_bytes INTEGER NOT NULL,
                    max_text_chars INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS authorized_actions (
                    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
                    action_id TEXT NOT NULL,
                    authorized_at TEXT NOT NULL,
                    PRIMARY KEY(run_id, action_id)
                );
                CREATE INDEX IF NOT EXISTS idx_approvals_run_action
                    ON research_approvals(run_id, action_id);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _run_from_row(row: sqlite3.Row) -> ResearchRun:
        return ResearchRun(
            run_id=row["run_id"],
            mode=ResearchMode(row["mode"]),
            scope_hosts=tuple(json.loads(row["scope_hosts"])),
            state=RunState(row["state"]),
            created_at=_dt(row["created_at"]),
        )

    @staticmethod
    def _approval_from_row(row: sqlite3.Row) -> Approval:
        return Approval(
            approval_id=row["approval_id"],
            run_id=row["run_id"],
            action_id=row["action_id"],
            url=row["url"],
            method=row["method"],
            max_bytes=row["max_bytes"],
            max_text_chars=row["max_text_chars"],
            state=ApprovalState(row["state"]),
            expires_at=_dt(row["expires_at"]),
        )

    def create_run(self, run: ResearchRun) -> ResearchRun:
        if run.state is not RunState.CREATED:
            raise ValueError("New research runs must start in CREATED state")
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO research_runs VALUES (?, ?, ?, ?, ?)",
                (run.run_id, run.mode.value, json.dumps(run.scope_hosts),
                 run.state.value, run.created_at.astimezone(timezone.utc).isoformat()),
            )
        return run

    def get_run(self, run_id: str) -> ResearchRun | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return self._run_from_row(row) if row else None

    def transition_run(self, run_id: str, new_state: RunState) -> ResearchRun:
        if not isinstance(new_state, RunState):
            raise ValueError("new_state must be a RunState")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(f"Unknown research run: {run_id}")
            current = RunState(row["state"])
            mode = ResearchMode(row["mode"])
            if new_state is RunState.AWAITING_APPROVAL and mode is not ResearchMode.ASSISTED:
                connection.rollback()
                raise ValueError("Only assisted runs can enter AWAITING_APPROVAL")
            if current is RunState.CREATED and new_state is RunState.RUNNING and mode is ResearchMode.ASSISTED:
                connection.rollback()
                raise ValueError("Assisted runs must request approval before starting")
            if current is RunState.PAUSED and new_state is RunState.RUNNING and mode is ResearchMode.ASSISTED:
                connection.rollback()
                raise ValueError("Assisted runs must obtain a new approval before resuming")
            if current is RunState.AWAITING_APPROVAL and new_state is RunState.RUNNING and mode is ResearchMode.ASSISTED:
                approved = connection.execute(
                    """SELECT 1 FROM research_approvals
                    WHERE run_id = ? AND state = ? AND expires_at > ? LIMIT 1""",
                    (run_id, ApprovalState.APPROVED.value, datetime.now(timezone.utc).isoformat()),
                ).fetchone()
                if approved is None:
                    connection.rollback()
                    raise ValueError("An active approval is required before an assisted run can resume")
            if new_state not in _ALLOWED_TRANSITIONS[current]:
                connection.rollback()
                raise ValueError(f"Invalid run transition: {current.value} -> {new_state.value}")
            connection.execute(
                "UPDATE research_runs SET state = ? WHERE run_id = ? AND state = ?",
                (new_state.value, run_id, current.value),
            )
            updated = connection.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            connection.commit()
        return self._run_from_row(updated)

    def create_approval(self, approval: Approval) -> Approval:
        if approval.state is not ApprovalState.PENDING:
            raise ValueError("New approvals must start in PENDING state")
        if approval.method != "GET":
            raise ValueError("Only GET actions can be approved")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            run_row = connection.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (approval.run_id,)
            ).fetchone()
            if run_row is None or RunState(run_row["state"]) is not RunState.AWAITING_APPROVAL:
                connection.rollback()
                raise ValueError("Approvals require an existing run awaiting approval")
            from .research_policy import normalize_public_url
            try:
                normalize_public_url(approval.url)
            except (TypeError, ValueError) as exc:
                connection.rollback()
                raise ValueError("Approval destination is not permitted") from exc
            connection.execute(
                """INSERT INTO research_approvals
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (approval.approval_id, approval.run_id, approval.action_id,
                 approval.url, approval.method, approval.max_bytes,
                 approval.max_text_chars, approval.state.value,
                 approval.expires_at.astimezone(timezone.utc).isoformat()),
            )
            connection.commit()
        return approval

    def decide_approval(self, approval_id: str, approved: bool) -> Approval:
        if not isinstance(approved, bool):
            raise ValueError("approved must be a boolean")
        target = ApprovalState.APPROVED if approved else ApprovalState.DENIED
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM research_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(f"Unknown approval: {approval_id}")
            if row["state"] != ApprovalState.PENDING.value:
                connection.rollback()
                raise ValueError("Only pending approvals can be decided")
            if _dt(row["expires_at"]) <= datetime.now(timezone.utc):
                connection.execute(
                    "UPDATE research_approvals SET state = ? WHERE approval_id = ?",
                    (ApprovalState.EXPIRED.value, approval_id),
                )
                connection.commit()
                raise ValueError("Approval has expired")
            connection.execute(
                "UPDATE research_approvals SET state = ? WHERE approval_id = ? AND state = ?",
                (target.value, approval_id, ApprovalState.PENDING.value),
            )
            updated = connection.execute(
                "SELECT * FROM research_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            connection.commit()
        return self._approval_from_row(updated)

    def revoke_approval(self, approval_id: str) -> Approval:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM research_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(f"Unknown approval: {approval_id}")
            if row["state"] != ApprovalState.APPROVED.value:
                connection.rollback()
                raise ValueError("Only approved, unused approvals can be revoked")
            connection.execute(
                "UPDATE research_approvals SET state = ? WHERE approval_id = ? AND state = ?",
                (ApprovalState.REVOKED.value, approval_id, ApprovalState.APPROVED.value),
            )
            updated = connection.execute(
                "SELECT * FROM research_approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            connection.commit()
        return self._approval_from_row(updated)

    def authorize_action(
        self, action: ResearchAction, approval_id: str | None = None,
        *, now: datetime | None = None,
    ) -> PolicyDecision:
        """Authorize one action; assisted approvals are consumed atomically."""
        current_time = now or datetime.now(timezone.utc)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            run_row = connection.execute(
                "SELECT * FROM research_runs WHERE run_id = ?", (action.run_id,)
            ).fetchone()
            if run_row is None:
                connection.rollback()
                return PolicyDecision(False, "run_not_found")
            run = self._run_from_row(run_row)
            already_authorized = connection.execute(
                "SELECT 1 FROM authorized_actions WHERE run_id = ? AND action_id = ?",
                (action.run_id, action.action_id),
            ).fetchone()
            if already_authorized:
                connection.rollback()
                return PolicyDecision(False, "action_already_authorized")
            approval = None
            if run.mode is ResearchMode.ASSISTED:
                if approval_id is None:
                    connection.rollback()
                    return PolicyDecision(False, "approval_required")
                approval_row = connection.execute(
                    "SELECT * FROM research_approvals WHERE approval_id = ?",
                    (approval_id,),
                ).fetchone()
                if approval_row is None:
                    connection.rollback()
                    return PolicyDecision(False, "approval_not_found")
                approval = self._approval_from_row(approval_row)
            elif approval_id is not None:
                connection.rollback()
                return PolicyDecision(False, "unexpected_approval")
            decision = evaluate_action(action, run, approval=approval, now=current_time)
            if not decision.allowed:
                connection.rollback()
                return decision
            try:
                connection.execute(
                    "INSERT INTO authorized_actions VALUES (?, ?, ?)",
                    (action.run_id, action.action_id, current_time.astimezone(timezone.utc).isoformat()),
                )
            except sqlite3.IntegrityError:
                connection.rollback()
                return PolicyDecision(False, "action_already_authorized")
            if approval is not None:
                changed = connection.execute(
                    """UPDATE research_approvals SET state = ?
                    WHERE approval_id = ? AND state = ? AND expires_at > ?""",
                    (ApprovalState.CONSUMED.value, approval_id,
                     ApprovalState.APPROVED.value, current_time.astimezone(timezone.utc).isoformat()),
                ).rowcount
                if changed != 1:
                    connection.rollback()
                    return PolicyDecision(False, "approval_already_consumed")
            connection.commit()
            return decision
