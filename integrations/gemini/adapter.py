"""Local function-call adapter for applications using the Gemini API."""
from __future__ import annotations
import asyncio
from typing import Any
from torbridge.mcp import MCPServer

async def execute_local_tool(name: str, arguments: dict[str, Any]) -> str:
    """Execute a Gemini function call against the local TorBridge core."""
    return await MCPServer().call_tool(name, arguments)

def execute_local_tool_sync(name: str, arguments: dict[str, Any]) -> str:
    return asyncio.run(execute_local_tool(name, arguments))
