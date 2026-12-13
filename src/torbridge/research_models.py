"""Typed, immutable records shared by TorBridge 0.2 research adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum


MAX_ACTION_BYTES = 512_000
MAX_EXTRACTED_TEXT_CHARS = 20_000


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware(value: datetime, field_name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be a timezone-aware datetime")


class ResearchMode(str, Enum):
    AUTONOMOUS = "autonomous"
    ASSISTED = "assisted"


class RunState(str, Enum):
    CREATED = "created"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    PAUSED = "paused"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    FAILED = "failed"


class ApprovalState(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    REVOKED = "revoked"
    CONSUMED = "consumed"


@dataclass(frozen=True)
class ResearchRun:
    run_id: str
    mode: ResearchMode
    scope_hosts: tuple[str, ...] = ()
    state: RunState = RunState.CREATED
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id must not be empty")
        if not isinstance(self.mode, ResearchMode):
            raise ValueError("mode must be a ResearchMode")
        if not isinstance(self.state, RunState):
            raise ValueError("state must be a RunState")
        _require_aware(self.created_at, "created_at")
        object.__setattr__(self, "scope_hosts", tuple(self.scope_hosts))


@dataclass(frozen=True)
class ResearchAction:
    run_id: str
    action_id: str
    url: str
    method: str = "GET"
    max_bytes: int = MAX_ACTION_BYTES
    max_text_chars: int = MAX_EXTRACTED_TEXT_CHARS
    expires_at: datetime = field(default_factory=lambda: _utc_now() + timedelta(minutes=5))

    def __post_init__(self) -> None:
        if not self.run_id.strip() or not self.action_id.strip():
            raise ValueError("run_id and action_id must not be empty")
        if not isinstance(self.url, str) or not self.url.strip():
            raise ValueError("url must not be empty")
        if not isinstance(self.method, str) or not self.method.strip():
            raise ValueError("method must not be empty")
        object.__setattr__(self, "method", self.method.upper())
        if not isinstance(self.max_bytes, int) or isinstance(self.max_bytes, bool) or not 1 <= self.max_bytes <= MAX_ACTION_BYTES:
            raise ValueError(f"max_bytes must be between 1 and {MAX_ACTION_BYTES}")
        if not isinstance(self.max_text_chars, int) or isinstance(self.max_text_chars, bool) or not 1 <= self.max_text_chars <= MAX_EXTRACTED_TEXT_CHARS:
            raise ValueError(f"max_text_chars must be between 1 and {MAX_EXTRACTED_TEXT_CHARS}")
        _require_aware(self.expires_at, "expires_at")


@dataclass(frozen=True)
class Approval:
    approval_id: str
    run_id: str
    action_id: str
    url: str
    method: str = "GET"
    max_bytes: int = MAX_ACTION_BYTES
    max_text_chars: int = MAX_EXTRACTED_TEXT_CHARS
    state: ApprovalState = ApprovalState.PENDING
    expires_at: datetime = field(default_factory=lambda: _utc_now() + timedelta(minutes=2))

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip() for value in (self.approval_id, self.run_id, self.action_id, self.url)):
            raise ValueError("approval_id, run_id, action_id and url must not be empty")
        if not isinstance(self.method, str) or not self.method.strip():
            raise ValueError("method must not be empty")
        object.__setattr__(self, "method", self.method.upper())
        if not isinstance(self.state, ApprovalState):
            raise ValueError("state must be an ApprovalState")
        if not isinstance(self.max_bytes, int) or isinstance(self.max_bytes, bool) or not 1 <= self.max_bytes <= MAX_ACTION_BYTES:
            raise ValueError(f"max_bytes must be between 1 and {MAX_ACTION_BYTES}")
        if not isinstance(self.max_text_chars, int) or isinstance(self.max_text_chars, bool) or not 1 <= self.max_text_chars <= MAX_EXTRACTED_TEXT_CHARS:
            raise ValueError(f"max_text_chars must be between 1 and {MAX_EXTRACTED_TEXT_CHARS}")
        _require_aware(self.expires_at, "expires_at")


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    run_id: str
    actor: str
    event_type: str
    timestamp: datetime = field(default_factory=_utc_now)
    action_id: str | None = None
    destination: str | None = None
    status: str | None = None

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.event_id, self.run_id, self.actor, self.event_type)):
            raise ValueError("event_id, run_id, actor and event_type must not be empty")
        _require_aware(self.timestamp, "timestamp")
        object.__setattr__(self, "timestamp", self.timestamp.astimezone(timezone.utc))
