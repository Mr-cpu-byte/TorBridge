"""Bounded background research runs built on TorBridge's read-only fetcher."""
from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from html import unescape
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

from .events import ResearchEventStore
from .safety import extract_readable_text, validate_target_url
from .socks5 import socks5_http_get

MAX_ACTIVE_RUNS = 4
MAX_RESULT_CHARS = 20_000
MAX_CACHED_RESULTS = 20
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\\s*>", re.IGNORECASE | re.DOTALL)


class ResearchService:
    """Starts, tracks and cancels bounded, read-only page fetches."""

    def __init__(
        self,
        store: ResearchEventStore,
        *,
        fetcher: Callable[[str], Awaitable[Any]] | None = None,
        proxy_host: str = "127.0.0.1",
        proxy_port: int = 9050,
    ) -> None:
        if proxy_host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("TorBridge only connects to a SOCKS5 proxy on this device")
        if not 1 <= proxy_port <= 65535:
            raise ValueError("SOCKS5 port must be between 1 and 65535")
        self.store = store
        self.fetcher = fetcher or (
            lambda url: socks5_http_get(url, proxy_host=proxy_host, proxy_port=proxy_port)
        )
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._results: OrderedDict[str, str] = OrderedDict()

    def start_fetch(self, url: str, client_id: str | None = None) -> dict[str, str]:
        validate_target_url(url)
        if len(self._tasks) >= MAX_ACTIVE_RUNS:
            raise RuntimeError("TorBridge already has the maximum number of active research runs")
        run_id = self.store.create_run(client_id)
        self.store.set_run_status(run_id, "running")
        self.store.append_event(run_id, "fetch_started", tool="research_start", url=url, status="running")
        task = asyncio.create_task(self._execute_fetch(run_id, url), name=f"torbridge-research-{run_id}")
        self._tasks[run_id] = task
        return {"run_id": run_id, "status": "running"}

    async def _execute_fetch(self, run_id: str, url: str) -> None:
        started = time.monotonic()
        try:
            response = await self.fetcher(url)
            if not isinstance(response.body, str):
                raise TypeError("Fetcher returned a non-text response")
            if "text/html" in response.content_type:
                text = extract_readable_text(response.body)
                match = _TITLE_RE.search(response.body)
                title = unescape(" ".join(match.group(1).split()))[:200] if match else urlsplit(url).hostname
            else:
                text = response.body[:MAX_RESULT_CHARS]
                title = urlsplit(url).hostname
            text = text[:MAX_RESULT_CHARS]
            self._results[run_id] = text
            self._results.move_to_end(run_id)
            while len(self._results) > MAX_CACHED_RESULTS:
                self._results.popitem(last=False)
            self.store.append_event(
                run_id,
                "fetch_completed",
                tool="research_start",
                url=url,
                status=str(response.status),
                duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                byte_count=len(response.body.encode("utf-8")),
                title=title,
                preview=text,
            )
            self.store.set_run_status(run_id, "completed")
        except asyncio.CancelledError:
            self.store.append_event(run_id, "fetch_cancelled", tool="research_start", url=url, status="cancelled")
            self.store.set_run_status(run_id, "cancelled")
            raise
        except Exception as exc:
            self.store.append_event(
                run_id,
                "fetch_failed",
                tool="research_start",
                url=url,
                status="failed",
                duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                error_code=type(exc).__name__,
                preview="The page could not be fetched. See the error code for details.",
            )
            self.store.set_run_status(run_id, "failed", error_code=type(exc).__name__)
        finally:
            self._tasks.pop(run_id, None)

    def get_run_status(self, run_id: str, after_event_id: int = 0, limit: int = 100) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        return {
            "run": run,
            "events": self.store.get_events(run_id, after_event_id=after_event_id, limit=limit),
        }

    def get_run_result(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        if run["status"] != "completed":
            raise ValueError("Research result is not ready")
        text = self._results.get(run_id)
        return {"run_id": run_id, "available": text is not None, "text": text or ""}

    async def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return self.get_run_status(run_id)

    async def wait_for_run(self, run_id: str) -> None:
        task = self._tasks.get(run_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
