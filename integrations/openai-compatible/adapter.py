"""Local executor for OpenAI-compatible function-call hosts."""
from __future__ import annotations
import asyncio
from typing import Any
from torbridge.mcp import MCPServer

async def execute_local_tool(name: str, arguments: dict[str, Any]) -> str:
    """Execute a validated function call in the local TorBridge process."""
    return await MCPServer().call_tool(name, arguments)

def execute_local_tool_sync(name: str, arguments: dict[str, Any]) -> str:
    return asyncio.run(execute_local_tool(name, arguments))
