"""Deterministic policy checks for read-only public-web research."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlunsplit

from .research_models import Approval, ApprovalState, ResearchAction, ResearchMode
from .safety import validate_target_url


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason_code: str
    normalized_url: str | None = None


def normalize_public_url(url: str) -> tuple[str, str]:
    """Validate and normalize a destination using the existing host allowlist."""
    parsed = validate_target_url(url)
    host = (parsed.hostname or "").rstrip(".").lower()
    port = parsed.port
    default_port = 443 if parsed.scheme.lower() == "https" else 80
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    normalized = urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "/", parsed.query, ""))
    return normalized, host


def _host_is_in_scope(host: str, scope_hosts: tuple[str, ...]) -> bool:
    for scope in scope_hosts:
        if not isinstance(scope, str):
            continue
        candidate = scope.strip().rstrip(".").lower()
        if not candidate:
            continue
        try:
            _, validated_scope = normalize_public_url(f"https://{candidate}/")
        except (TypeError, ValueError):
            continue
        if host == validated_scope or host.endswith("." + validated_scope):
            return True
    return False


def evaluate_action(
    action: ResearchAction,
    mode: ResearchMode,
    *,
    scope_hosts: tuple[str, ...] | None = None,
    approval: Approval | None = None,
    now: datetime | None = None,
) -> PolicyDecision:
    """Evaluate one action; approval objects must come from the approval service.

    The assisted-mode approval comparison is deliberately exact. Callers must
    obtain `approval` from the trusted local approval store, never from an agent.
    """
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    if action.method != "GET":
        return PolicyDecision(False, "method_not_allowed")
    if action.expires_at <= current_time:
        return PolicyDecision(False, "action_expired")
    try:
        normalized_url, host = normalize_public_url(action.url)
    except (TypeError, ValueError):
        return PolicyDecision(False, "invalid_destination")

    if mode == ResearchMode.AUTONOMOUS:
        if not scope_hosts:
            return PolicyDecision(False, "scope_required", normalized_url)
        if not _host_is_in_scope(host, tuple(scope_hosts)):
            return PolicyDecision(False, "outside_scope", normalized_url)
        return PolicyDecision(True, "allowed", normalized_url)

    if mode == ResearchMode.ASSISTED:
        if approval is None:
            return PolicyDecision(False, "approval_required", normalized_url)
        if approval.state != ApprovalState.APPROVED or approval.expires_at <= current_time:
            return PolicyDecision(False, "approval_not_current", normalized_url)
        try:
            approved_url, _ = normalize_public_url(approval.url)
        except (TypeError, ValueError):
            return PolicyDecision(False, "approval_mismatch", normalized_url)
        exact_match = (
            approval.run_id == action.run_id
            and approval.action_id == action.action_id
            and approval.method == action.method
            and approval.max_bytes == action.max_bytes
            and approval.max_text_chars == action.max_text_chars
            and approved_url == normalized_url
        )
        if not exact_match:
            return PolicyDecision(False, "approval_mismatch", normalized_url)
        return PolicyDecision(True, "allowed", normalized_url)

    return PolicyDecision(False, "unknown_mode", normalized_url)
