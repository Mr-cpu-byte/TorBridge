"""Normalized process, Arti RPC, bootstrap and SOCKS health states."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ProcessState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


class RpcState(str, Enum):
    UNAVAILABLE = "unavailable"
    CONNECTING = "connecting"
    READY = "ready"
    FAILED = "failed"


class BootstrapState(str, Enum):
    UNKNOWN = "unknown"
    BOOTSTRAPPING = "bootstrapping"
    READY = "ready"
    BLOCKED = "blocked"


class SocksState(str, Enum):
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class BootstrapStatus:
    """Arti bootstrap state; fraction is approximate, not monotonic progress."""

    state: BootstrapState
    fraction: float | None = None
    blocked_reason: str | None = None

    @classmethod
    def from_rpc_payload(cls, payload: dict[str, Any]) -> "BootstrapStatus":
        """Validate and normalize the documented arti:get_client_status result."""
        if not isinstance(payload, dict):
            raise ValueError("Arti status payload must be an object")

        ready = payload.get("ready")
        fraction = payload.get("fraction")
        blocked = payload.get("blocked")

        if type(ready) is not bool:
            raise ValueError("Arti status field 'ready' must be a boolean")
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)):
            raise ValueError("Arti status field 'fraction' must be a number")
        fraction = float(fraction)
        if not math.isfinite(fraction) or not 0.0 <= fraction <= 1.0:
            raise ValueError("Arti status field 'fraction' must be between 0 and 1")
        if blocked is not None and not isinstance(blocked, str):
            raise ValueError("Arti status field 'blocked' must be a string or null")

        reason = None
        if isinstance(blocked, str):
            printable = "".join(character for character in blocked if character.isprintable())
            reason = printable.strip()[:256] or None

        if ready:
            state = BootstrapState.READY
        elif reason:
            state = BootstrapState.BLOCKED
        else:
            state = BootstrapState.BOOTSTRAPPING

        return cls(state=state, fraction=fraction, blocked_reason=reason)


@dataclass(frozen=True)
class TorStatus:
    """Combined status. All four layers must be healthy before reporting ready."""

    process_state: ProcessState
    rpc_state: RpcState
    bootstrap: BootstrapStatus
    socks_state: SocksState

    @property
    def is_ready(self) -> bool:
        return (
            self.process_state is ProcessState.RUNNING
            and self.rpc_state is RpcState.READY
            and self.bootstrap.state is BootstrapState.READY
            and self.socks_state is SocksState.READY
        )
