import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from torbridge.events import ResearchEventStore
from torbridge.research import MAX_RESEARCH_SOURCES, ResearchService


class ResearchServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ResearchEventStore(Path(self.temp.name) / "runs.sqlite3")

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_fetch_run_records_progress_and_keeps_bounded_result_in_memory(self):
        async def fetcher(url):
            await asyncio.sleep(0)
            return SimpleNamespace(status=200, content_type="text/plain", body="A useful page result")

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_fetch("https://docs.python.org/", client_id="test-agent")
        await service.wait_for_run(started["run_id"])
        status = service.get_run_status(started["run_id"])
        result = service.get_run_result(started["run_id"])
        self.assertEqual(status["run"]["status"], "completed")
        self.assertIn("source_fetch_started", [event["event_type"] for event in status["events"]])
        self.assertIn("source_fetch_completed", [event["event_type"] for event in status["events"]])
        self.assertEqual(result["text"], "A useful page result")

    async def test_html_source_title_is_recorded(self):
        async def fetcher(url):
            return SimpleNamespace(
                status=200,
                content_type="text/html; charset=utf-8",
                body="<html><head><title>Python Documentation</title></head><body><p>Docs content</p></body></html>",
            )

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_fetch("https://docs.python.org/")
        await service.wait_for_run(started["run_id"])
        events = service.get_run_status(started["run_id"])["events"]
        completed = next(event for event in events if event["event_type"] == "source_fetch_completed")
        self.assertEqual(completed["title"], "Python Documentation")

    async def test_multi_source_run_fetches_all_sources_and_returns_each_result(self):
        requested = []

        async def fetcher(url):
            requested.append(url)
            await asyncio.sleep(0)
            return SimpleNamespace(status=200, content_type="text/plain", body=f"Content for {url}")

        service = ResearchService(self.store, fetcher=fetcher)
        urls = ["https://docs.python.org/", "https://docs.rs/", "https://modelcontextprotocol.io/"]
        started = service.start_research(urls, client_id="research-agent")
        await service.wait_for_run(started["run_id"])

        result = service.get_run_result(started["run_id"])
        events = service.get_run_status(started["run_id"])["events"]
        self.assertEqual(started["source_count"], 3)
        self.assertCountEqual(requested, urls)
        self.assertEqual(len(result["sources"]), 3)
        self.assertEqual({source["url"] for source in result["sources"]}, set(urls))
        self.assertEqual(result["successful_sources"], 3)
        self.assertEqual(result["failed_sources"], 0)
        self.assertEqual(sum(event["event_type"] == "source_fetch_completed" for event in events), 3)
        self.assertEqual(service.get_run_status(started["run_id"])["run"]["status"], "completed")

    async def test_multi_source_run_is_partial_when_some_sources_fail(self):
        async def fetcher(url):
            await asyncio.sleep(0)
            if url == "https://docs.rs/":
                raise TimeoutError("private details must not be logged")
            return SimpleNamespace(status=200, content_type="text/plain", body="available")

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_research(["https://docs.python.org/", "https://docs.rs/"])
        await service.wait_for_run(started["run_id"])

        run = service.get_run_status(started["run_id"])["run"]
        result = service.get_run_result(started["run_id"])
        self.assertEqual(run["status"], "partial")
        self.assertEqual(result["successful_sources"], 1)
        self.assertEqual(result["failed_sources"], 1)
        self.assertEqual([s["status"] for s in result["sources"]].count("failed"), 1)

    async def test_all_failed_sources_mark_run_failed(self):
        async def fetcher(url):
            raise TimeoutError("do not expose this")

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_research(["https://docs.python.org/", "https://docs.rs/"])
        await service.wait_for_run(started["run_id"])
        self.assertEqual(service.get_run_status(started["run_id"])["run"]["status"], "failed")
        result = service.get_run_result(started["run_id"])
        self.assertEqual(result["failed_sources"], 2)
        self.assertTrue(all(source["error_code"] == "TimeoutError" for source in result["sources"]))
        self.assertNotIn("do not expose", str(result))

    async def test_rejects_all_invalid_sources_before_creating_a_run(self):
        service = ResearchService(self.store, fetcher=lambda url: None)
        with self.assertRaises(ValueError):
            service.start_research(["https://docs.python.org/", "https://example.com/"])
        self.assertEqual(self.store.get_events("not-a-run"), [])

    async def test_rejects_empty_and_oversized_source_lists(self):
        service = ResearchService(self.store, fetcher=lambda url: None)
        with self.assertRaises(ValueError):
            service.start_research([])
        with self.assertRaises(ValueError):
            service.start_research(["https://docs.python.org/"] * (MAX_RESEARCH_SOURCES + 1))

    async def test_duplicate_sources_are_fetched_only_once(self):
        requested = []

        async def fetcher(url):
            requested.append(url)
            return SimpleNamespace(status=200, content_type="text/plain", body="one")

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_research(["https://docs.python.org/", "https://docs.python.org/"])
        await service.wait_for_run(started["run_id"])
        self.assertEqual(started["source_count"], 1)
        self.assertEqual(requested, ["https://docs.python.org/"])

    async def test_source_concurrency_is_bounded(self):
        active = 0
        peak = 0
        release = asyncio.Event()
        all_started = asyncio.Event()

        async def fetcher(url):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if peak == 2:
                all_started.set()
            await release.wait()
            active -= 1
            return SimpleNamespace(status=200, content_type="text/plain", body="done")

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=2)
        urls = ["https://docs.python.org/", "https://docs.rs/", "https://modelcontextprotocol.io/"]
        started = service.start_research(urls)
        await asyncio.wait_for(all_started.wait(), timeout=1)
        self.assertEqual(peak, 2)
        release.set()
        await service.wait_for_run(started["run_id"])
        self.assertEqual(peak, 2)

    async def test_cancel_only_cancels_the_selected_run_and_all_its_sources(self):
        both_started = asyncio.Event()
        started_count = 0

        async def fetcher(url):
            nonlocal started_count
            started_count += 1
            if started_count == 2:
                both_started.set()
            await asyncio.Event().wait()

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=2)
        first = service.start_research(["https://docs.python.org/", "https://docs.rs/"])
        second = service.start_research(["https://modelcontextprotocol.io/"])
        await both_started.wait()
        await service.cancel_run(first["run_id"])
        self.assertEqual(service.get_run_status(first["run_id"])["run"]["status"], "cancelled")
        self.assertEqual(service.get_run_status(second["run_id"])["run"]["status"], "running")
        await service.cancel_run(second["run_id"])

    async def test_fetch_failure_is_recorded_without_leaking_exception_text(self):
        async def fetcher(url):
            raise RuntimeError("authorization=verysecret failed")

        service = ResearchService(self.store, fetcher=fetcher)
        started = service.start_fetch("https://docs.python.org/")
        await service.wait_for_run(started["run_id"])
        status = service.get_run_status(started["run_id"])
        self.assertEqual(status["run"]["status"], "failed")
        self.assertNotIn("verysecret", str(status))

    async def test_rejects_non_allowlisted_target_before_creating_run(self):
        service = ResearchService(self.store, fetcher=lambda url: None)
        with self.assertRaises(ValueError):
            service.start_fetch("https://example.com/")

    async def test_unknown_run_is_rejected(self):
        service = ResearchService(self.store, fetcher=lambda url: None)
        with self.assertRaises(ValueError):
            service.get_run_status("missing")


if __name__ == "__main__":
    unittest.main()
