"""Local function-call adapter; keep one executor for the full conversation."""
from __future__ import annotations

from typing import Any

from torbridge.local_tools import LocalToolExecutor


def create_executor(**kwargs: Any) -> LocalToolExecutor:
    """Create one executor at application startup and reuse it for every tool call."""
    return LocalToolExecutor(**kwargs)


async def execute_local_tool(
    executor: LocalToolExecutor,
    name: str,
    arguments: dict[str, Any],
) -> str:
    """Execute a provider function call through the persistent local TorBridge core."""
    return await executor.execute(name, arguments)
