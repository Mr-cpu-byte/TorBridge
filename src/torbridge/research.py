"""Bounded multi-source research runs built on TorBridge's read-only fetcher."""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from collections import OrderedDict
from html import unescape
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

from .events import ResearchEventStore
from .safety import extract_readable_text, validate_target_url
from .socks5 import socks5_http_get

MAX_ACTIVE_RUNS = 4
MAX_RESEARCH_SOURCES = 5
DEFAULT_SOURCE_CONCURRENCY = 2
MAX_RESULT_CHARS = 20_000
MAX_CACHED_RESULTS = 20
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\s*>", re.IGNORECASE | re.DOTALL)


@dataclass
class _RunControl:
    """In-memory scheduling controls for one bounded research run."""

    urls: list[str]
    resume_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    started_event: asyncio.Event = field(default_factory=asyncio.Event)
    dispatch_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    next_index: int = 0
    started_indices: set[int] = field(default_factory=set)
    results: list[dict[str, Any] | None] = field(default_factory=list)


class ResearchService:
    """Starts, tracks and cancels bounded multi-source read-only research runs."""

    def __init__(
        self,
        store: ResearchEventStore,
        *,
        fetcher: Callable[[str], Awaitable[Any]] | None = None,
        proxy_host: str = "127.0.0.1",
        proxy_port: int = 9050,
        max_concurrent_sources: int = DEFAULT_SOURCE_CONCURRENCY,
    ) -> None:
        if proxy_host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("TorBridge only connects to a SOCKS5 proxy on this device")
        if not 1 <= proxy_port <= 65535:
            raise ValueError("SOCKS5 port must be between 1 and 65535")
        if not 1 <= max_concurrent_sources <= MAX_RESEARCH_SOURCES:
            raise ValueError("Source concurrency must be between 1 and the maximum source count")
        self.store = store
        self.fetcher = fetcher or (
            lambda url: socks5_http_get(url, proxy_host=proxy_host, proxy_port=proxy_port)
        )
        self.max_concurrent_sources = max_concurrent_sources
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._controls: dict[str, _RunControl] = {}
        self._results: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._control_poller: asyncio.Task[None] | None = None

    def start_fetch(self, url: str, client_id: str | None = None) -> dict[str, Any]:
        """Backward-compatible single-URL entry point."""
        return self.start_research([url], client_id=client_id)

    def start_research(self, urls: list[str], client_id: str | None = None) -> dict[str, Any]:
        """Start a run for up to five distinct, prevalidated documentation URLs."""
        if not isinstance(urls, list) or not urls:
            raise ValueError("Provide between 1 and 5 source URLs")
        if len(urls) > MAX_RESEARCH_SOURCES:
            raise ValueError(f"A research run may contain at most {MAX_RESEARCH_SOURCES} sources")
        if any(not isinstance(url, str) for url in urls):
            raise ValueError("Every source URL must be a string")

        # Validate the entire batch before creating a run or scheduling any network activity.
        validated: list[str] = []
        seen: set[str] = set()
        for url in urls:
            parsed = validate_target_url(url)
            canonical = parsed.geturl()
            if canonical not in seen:
                seen.add(canonical)
                validated.append(canonical)
        if not validated:
            raise ValueError("At least one distinct source URL is required")
        if len(self._tasks) >= MAX_ACTIVE_RUNS:
            raise RuntimeError("TorBridge already has the maximum number of active research runs")

        # Fail before touching persistent state if called outside an active event loop.
        # This prevents orphaned "running" rows when create_task would otherwise fail.
        loop = asyncio.get_running_loop()
        run_id = self.store.create_run(client_id)
        self.store.append_event(
            run_id, "research_started", tool="research_start",
            status="running", preview=f"Starting research across {len(validated)} sources",
        )
        self.store.set_run_status(run_id, "running")
        control = _RunControl(urls=validated, results=[None] * len(validated))
        control.resume_event.set()
        self._controls[run_id] = control
        task = loop.create_task(
            self._execute_research(run_id, control),
            name=f"torbridge-research-{run_id}",
        )
        self._tasks[run_id] = task
        self._ensure_control_poller()
        return {"run_id": run_id, "status": "running", "source_count": len(validated)}

    def _ensure_control_poller(self) -> None:
        if self._control_poller is None or self._control_poller.done():
            self._control_poller = asyncio.create_task(
                self._poll_control_requests(),
                name="torbridge-research-control-poller",
            )

    async def _poll_control_requests(self) -> None:
        while True:
            owned_run_ids = tuple(self._controls)
            requests = self.store.claim_control_requests(run_ids=owned_run_ids)
            for request in requests:
                request_id = request["request_id"]
                try:
                    action = request["action"]
                    run_id = request["run_id"]
                    if action == "pause":
                        await self.pause_run(run_id)
                    elif action == "resume":
                        await self.resume_run(run_id)
                    elif action == "cancel":
                        await self.cancel_run(run_id)
                    self.store.complete_control_request(
                        request_id,
                        status="completed",
                    )
                except Exception as exc:
                    self.store.complete_control_request(
                        request_id,
                        status="failed",
                        error_code=type(exc).__name__,
                    )
            if not self._tasks and not self.store.has_pending_control_requests(run_ids=tuple(self._controls)):
                return
            await asyncio.sleep(0.25)

    async def close(self) -> None:
        """Stop this service's runs and fail only its unfinished control requests."""
        owned_run_ids = tuple(self._controls)
        tasks = list(self._tasks.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._control_poller is not None:
            self._control_poller.cancel()
            await asyncio.gather(self._control_poller, return_exceptions=True)
            self._control_poller = None
        self.store.fail_unfinished_control_requests(
            owned_run_ids,
            error_code="process_shutdown",
        )

    async def _fetch_source(
        self,
        run_id: str,
        url: str,
        semaphore: asyncio.Semaphore,
    ) -> dict[str, Any]:
        started = time.monotonic()
        await semaphore.acquire()
        self.store.append_event(
            run_id, "source_fetch_started", tool="research_fetch", url=url, status="running"
        )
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
            source = {
                "url": url,
                "status": "completed",
                "http_status": response.status,
                "title": title,
                "text": text,
                "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                "byte_count": len(response.body.encode("utf-8")),
            }
            self.store.append_event(
                run_id, "source_fetch_completed", tool="research_fetch", url=url,
                status=str(response.status), duration_ms=source["duration_ms"],
                byte_count=source["byte_count"], title=title, preview=text,
            )
            return source
        except asyncio.CancelledError:
            self.store.append_event(
                run_id, "source_fetch_cancelled", tool="research_fetch", url=url, status="cancelled"
            )
            raise
        except Exception as exc:
            error_code = type(exc).__name__
            self.store.append_event(
                run_id, "source_fetch_failed", tool="research_fetch", url=url,
                status="failed", duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                error_code=error_code,
                preview="This source could not be fetched. See the error code for details.",
            )
            return {
                "url": url,
                "status": "failed",
                "error_code": error_code,
                "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
            }
        finally:
            semaphore.release()

    async def _execute_research(self, run_id: str, control: _RunControl) -> None:
        control.started_event.set()
        semaphore = asyncio.Semaphore(self.max_concurrent_sources)

        async def worker() -> None:
            while True:
                await control.resume_event.wait()
                async with control.dispatch_lock:
                    if control.cancel_event.is_set():
                        return
                    if not control.resume_event.is_set():
                        continue
                    if control.next_index >= len(control.urls):
                        return
                    index = control.next_index
                    control.next_index += 1
                    control.started_indices.add(index)

                source = await self._fetch_source(run_id, control.urls[index], semaphore)
                control.results[index] = source

        try:
            workers = [
                asyncio.create_task(worker(), name=f"torbridge-worker-{run_id}-{index}")
                for index in range(min(self.max_concurrent_sources, len(control.urls)))
            ]
            await asyncio.gather(*workers)
            if control.cancel_event.is_set():
                raise asyncio.CancelledError

            sources = [
                source if source is not None else {"url": url, "status": "not_started"}
                for url, source in zip(control.urls, control.results)
            ]
            successful = sum(source["status"] == "completed" for source in sources)
            failed = sum(source["status"] == "failed" for source in sources)
            status = "failed" if successful == 0 else "partial" if failed else "completed"
            result = {
                "run_id": run_id,
                "status": status,
                "successful_sources": successful,
                "failed_sources": failed,
                "cancelled_sources": 0,
                "not_started_sources": 0,
                "sources": sources,
                "text": sources[0].get("text", "") if len(sources) == 1 else "",
            }
            self._cache_result(run_id, result)
            self.store.append_event(
                run_id, "research_completed", tool="research_start", status=status,
                preview=f"{successful} source(s) completed; {failed} source(s) failed",
            )
            self.store.set_run_status(run_id, status)
        except asyncio.CancelledError:
            sources = []
            for index, url in enumerate(control.urls):
                source = control.results[index]
                if source is None:
                    source = {
                        "url": url,
                        "status": "cancelled" if index in control.started_indices else "not_started",
                    }
                sources.append(source)
            successful = sum(source["status"] == "completed" for source in sources)
            failed = sum(source["status"] == "failed" for source in sources)
            cancelled = sum(source["status"] == "cancelled" for source in sources)
            not_started = sum(source["status"] == "not_started" for source in sources)
            result = {
                "run_id": run_id,
                "status": "cancelled",
                "successful_sources": successful,
                "failed_sources": failed,
                "cancelled_sources": cancelled,
                "not_started_sources": not_started,
                "sources": sources,
                "text": sources[0].get("text", "") if len(sources) == 1 else "",
            }
            self._cache_result(run_id, result)
            self.store.append_event(
                run_id, "research_cancelled", tool="research_start", status="cancelled",
                preview=f"Cancelled; {successful} source(s) completed, {not_started} not started",
            )
            self.store.set_run_status(run_id, "cancelled")
            raise
        except Exception as exc:
            self.store.append_event(
                run_id, "research_failed", tool="research_start", status="failed",
                error_code=type(exc).__name__,
                preview="The research run could not be completed.",
            )
            self.store.set_run_status(run_id, "failed", error_code=type(exc).__name__)
        finally:
            self._tasks.pop(run_id, None)
            self._controls.pop(run_id, None)

    def _cache_result(self, run_id: str, result: dict[str, Any]) -> None:
        self._results[run_id] = result
        self._results.move_to_end(run_id)
        while len(self._results) > MAX_CACHED_RESULTS:
            self._results.popitem(last=False)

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
        if run["status"] not in {"completed", "partial", "failed", "cancelled"}:
            raise ValueError("Research result is not ready")
        result = self._results.get(run_id)
        if result is None:
            return {
                "run_id": run_id,
                "status": run["status"],
                "available": False,
                "message": "The bounded in-memory result cache no longer contains this run.",
                "sources": [],
            }
        return {"available": True, **result}

    async def pause_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        if run["status"] != "running":
            return self.get_run_status(run_id)
        control = self._controls.get(run_id)
        if control is None:
            return self.get_run_status(run_id)

        async with control.dispatch_lock:
            current = self.store.get_run(run_id)
            if current is not None and current["status"] == "running" and not control.cancel_event.is_set():
                control.resume_event.clear()
                self.store.append_event(
                    run_id, "research_paused", tool="research_run_control", status="paused",
                    preview="New source scheduling paused; in-flight sources may finish",
                )
                self.store.set_run_status(run_id, "paused")
        return self.get_run_status(run_id)

    async def resume_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        if run["status"] != "paused":
            return self.get_run_status(run_id)
        control = self._controls.get(run_id)
        if control is None:
            return self.get_run_status(run_id)

        async with control.dispatch_lock:
            current = self.store.get_run(run_id)
            if current is not None and current["status"] == "paused" and not control.cancel_event.is_set():
                control.resume_event.set()
                self.store.append_event(
                    run_id, "research_resumed", tool="research_run_control", status="running",
                    preview="Research scheduling resumed for remaining sources",
                )
                self.store.set_run_status(run_id, "running")
        return self.get_run_status(run_id)

    async def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("Unknown research run")
        if run["status"] in {"completed", "partial", "failed", "cancelled"}:
            return self.get_run_status(run_id)

        control = self._controls.get(run_id)
        task = self._tasks.get(run_id)
        if control is not None and task is not None and not task.done():
            async with control.dispatch_lock:
                control.cancel_event.set()
                control.resume_event.set()
            await control.started_event.wait()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return self.get_run_status(run_id)

    async def wait_for_run(self, run_id: str) -> None:
        task = self._tasks.get(run_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
