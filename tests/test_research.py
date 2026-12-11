import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from torbridge.events import ResearchEventStore
from torbridge.research import ResearchService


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
        self.assertIn("fetch_started", [event["event_type"] for event in status["events"]])
        self.assertIn("fetch_completed", [event["event_type"] for event in status["events"]])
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
        completed = next(event for event in events if event["event_type"] == "fetch_completed")
        self.assertEqual(completed["title"], "Python Documentation")

    async def test_cancel_only_cancels_the_selected_run(self):
        both_started = asyncio.Event()
        started_count = 0

        async def fetcher(url):
            nonlocal started_count
            started_count += 1
            if started_count == 2:
                both_started.set()
            await asyncio.Event().wait()

        service = ResearchService(self.store, fetcher=fetcher)
        first = service.start_fetch("https://docs.python.org/")
        second = service.start_fetch("https://docs.python.org/3/")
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
