"""Persistent local function executor for API providers without MCP support."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from .arti_sidecar import ArtiSidecarClient
from .events import ResearchEventStore
from .mcp import MCPServer
from .research import ResearchService


_TOOL_ARGUMENTS: dict[str, tuple[set[str], set[str]]] = {
    "tor_connection_status": (set(), set()),
    "tor_fetch_page": ({"url"}, {"url"}),
    "research_start": ({"urls"}, {"urls"}),
    "research_run_status": ({"run_id"}, {"run_id", "after_event_id", "limit"}),
    "research_run_result": ({"run_id"}, {"run_id"}),
    "research_run_control_text": ({"run_id", "action"}, {"run_id", "action"}),
    "arti_status": (set(), set()),
}


class LocalToolExecutor:
    """One persistent executor per host application and event loop.

    Reuse the instance for the full conversation: active tasks and fetched result
    bodies are process-local and are not shared across independent executors.
    """

    def __init__(
        self,
        *,
        proxy_host: str | None = None,
        proxy_port: int | None = None,
        data_dir: str | Path | None = None,
        proxy: Any | None = None,
        research_service: Any | None = None,
        arti_client: Any | None = None,
    ) -> None:
        self.proxy = proxy if proxy is not None else MCPServer(proxy_host, proxy_port)
        if research_service is None:
            if data_dir is None:
                data_dir = os.getenv("TORBRIDGE_DATA_DIR")
            storage_dir = Path(data_dir).expanduser() if data_dir else Path.home() / ".torbridge"
            store = ResearchEventStore(storage_dir / "research.sqlite3")
            research_service = ResearchService(
                store,
                proxy_host=self.proxy.proxy_host,
                proxy_port=self.proxy.proxy_port,
            )
        self.research_service = research_service
        self.arti_client_error: str | None = None
        if arti_client is not None:
            self.arti_client = arti_client
        else:
            try:
                self.arti_client = ArtiSidecarClient.from_environment()
            except (OSError, ValueError):
                # Arti is optional; a stale or invalid sidecar setting must not
                # prevent the independent read-only research tools from starting.
                self.arti_client = None
                self.arti_client_error = "Configured Arti sidecar is unavailable"

    async def execute(self, name: str, arguments: dict[str, Any]) -> str:
        if not isinstance(arguments, dict):
            raise ValueError("Function arguments must be an object")
        contract = _TOOL_ARGUMENTS.get(name)
        if contract is None:
            raise ValueError(f"Unknown tool: {name}")
        required, allowed = contract
        supplied = set(arguments)
        if not required.issubset(supplied):
            raise ValueError("Missing required function arguments")
        if not supplied.issubset(allowed):
            raise ValueError("Unexpected function arguments")

        if name == "tor_connection_status":
            return await self.proxy.connection_status()
        if name == "tor_fetch_page":
            return await self.proxy.call_tool(name, arguments)
        if name == "arti_status":
            if self.arti_client is None:
                return json.dumps({
                    "configured": False,
                    "error": self.arti_client_error or "Arti sidecar is not configured",
                })
            result = await asyncio.to_thread(self.arti_client.status)
            return json.dumps({"configured": True, "status": result}, ensure_ascii=False)
        if name == "research_start":
            result = self.research_service.start_research(arguments["urls"])
        elif name == "research_run_status":
            result = self.research_service.get_run_status(
                arguments["run_id"],
                after_event_id=arguments.get("after_event_id", 0),
                limit=arguments.get("limit", 100),
            )
        elif name == "research_run_result":
            result = self.research_service.get_run_result(arguments["run_id"])
        elif name == "research_run_control_text":
            run_id = arguments["run_id"]
            action = arguments["action"]
            if action == "pause":
                result = await self.research_service.pause_run(run_id)
            elif action == "resume":
                result = await self.research_service.resume_run(run_id)
            elif action == "cancel":
                result = await self.research_service.cancel_run(run_id)
            else:
                raise ValueError("action must be pause, resume or cancel")
        else:
            raise ValueError(f"Unknown tool: {name}")
        return json.dumps(result, ensure_ascii=False)

    async def close(self) -> None:
        close = getattr(self.research_service, "close", None)
        if close is not None:
            await close()
        if self.arti_client is not None:
            close_arti = getattr(self.arti_client, "close", None)
            if close_arti is not None:
                await asyncio.to_thread(close_arti)
