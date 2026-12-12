"""Stable import surface for local API-provider function calling."""
from __future__ import annotations

from typing import Any

from .local_tools import LocalToolExecutor


def create_executor(**kwargs: Any) -> LocalToolExecutor:
    """Create one executor at host startup and reuse it for the conversation."""
    return LocalToolExecutor(**kwargs)


async def execute_local_tool(
    executor: LocalToolExecutor,
    name: str,
    arguments: dict[str, Any],
) -> str:
    """Execute one provider function call through the persistent local core."""
    return await executor.execute(name, arguments)
