import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from torbridge.events import ResearchEventStore
from torbridge.research import ResearchService


class ResearchControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ResearchEventStore(Path(self.temp.name) / "runs.sqlite3")

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_startup_does_not_recover_another_process_active_run(self):
        active_run = self.store.create_run(client_id="other-agent")
        self.store.set_run_status(active_run, "running")

        service = ResearchService(self.store, fetcher=lambda url: None)
        try:
            self.assertEqual(self.store.get_run(active_run)["status"], "running")
        finally:
            await service.close()

    async def test_pause_stops_new_sources_and_resume_continues_without_refetch(self):
        urls = [
            "https://docs.python.org/",
            "https://docs.rs/",
            "https://modelcontextprotocol.io/",
        ]
        requested = []
        first_started = asyncio.Event()
        first_release = asyncio.Event()
        first_fetch_returned = asyncio.Event()

        async def fetcher(url):
            requested.append(url)
            if url == urls[0]:
                first_started.set()
                await first_release.wait()
                first_fetch_returned.set()
            return SimpleNamespace(status=200, content_type="text/plain", body=f"result {url}")

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=1)
        started = service.start_research(urls)
        run_id = started["run_id"]
        await asyncio.wait_for(first_started.wait(), timeout=1)

        await service.pause_run(run_id)
        await service.pause_run(run_id)
        first_release.set()
        await asyncio.wait_for(first_fetch_returned.wait(), timeout=1)

        async def first_source_recorded():
            while not any(
                event["event_type"] == "source_fetch_completed" and event["url"] == urls[0]
                for event in service.get_run_status(run_id)["events"]
            ):
                await asyncio.sleep(0)

        await asyncio.wait_for(first_source_recorded(), timeout=1)
        self.assertEqual(service.get_run_status(run_id)["run"]["status"], "paused")
        self.assertEqual(requested, [urls[0]])

        await service.resume_run(run_id)
        await service.resume_run(run_id)
        await service.wait_for_run(run_id)

        self.assertEqual(requested, urls)
        result = service.get_run_result(run_id)
        self.assertEqual(result["status"], "completed")
        self.assertEqual([source["status"] for source in result["sources"]], ["completed"] * 3)


    async def test_desktop_control_queue_pauses_and_resumes_active_run(self):
        urls = ["https://docs.python.org/", "https://docs.rs/"]
        requested = []
        first_started = asyncio.Event()
        first_release = asyncio.Event()
        first_returned = asyncio.Event()

        async def fetcher(url):
            requested.append(url)
            if url == urls[0]:
                first_started.set()
                await first_release.wait()
                first_returned.set()
            return SimpleNamespace(status=200, content_type="text/plain", body=f"result {url}")

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=1)
        run_id = service.start_research(urls)["run_id"]
        await asyncio.wait_for(first_started.wait(), timeout=1)

        pause_request = self.store.queue_control_request(run_id, "pause")
        await self._wait_for_control_request(pause_request)
        self.assertEqual(self.store.get_run(run_id)["status"], "paused")

        first_release.set()
        await asyncio.wait_for(first_returned.wait(), timeout=1)
        await asyncio.sleep(0.05)
        self.assertEqual(requested, [urls[0]])

        resume_request = self.store.queue_control_request(run_id, "resume")
        await self._wait_for_control_request(resume_request)
        await service.wait_for_run(run_id)
        self.assertEqual(requested, urls)
        self.assertEqual(self.store.get_run(run_id)["status"], "completed")
        await service.close()

    async def _wait_for_control_request(self, request_id):
        for _ in range(100):
            request = self.store.get_control_request(request_id)
            if request and request["status"] in {"completed", "failed"}:
                self.assertEqual(request["status"], "completed", request.get("error_code"))
                return
            await asyncio.sleep(0.01)
        self.fail("control request was not processed by the research service")

    async def test_service_shutdown_fails_its_unfinished_control_requests(self):
        started = asyncio.Event()

        async def fetcher(url):
            started.set()
            await asyncio.Event().wait()

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=1)
        run_id = service.start_research(["https://docs.python.org/"])["run_id"]
        await asyncio.wait_for(started.wait(), timeout=1)

        pending_id = self.store.queue_control_request(run_id, "pause")
        processing_id = self.store.queue_control_request(run_id, "cancel")
        self.store.claim_control_requests(run_ids=[run_id], limit=1)

        await service.close()

        for request_id in (pending_id, processing_id):
            request = self.store.get_control_request(request_id)
            self.assertEqual(request["status"], "failed")
            self.assertEqual(request["error_code"], "process_shutdown")


    async def test_recovery_marks_interrupted_runs_failed(self):
        running = self.store.create_run()
        paused = self.store.create_run()
        foreign_run = self.store.create_run()
        self.store.set_run_status(running, "running")
        self.store.set_run_status(paused, "running")
        self.store.set_run_status(paused, "paused")
        self.store.set_run_status(foreign_run, "running")

        recovered = self.store.recover_interrupted_runs([running, paused])
        self.assertCountEqual(recovered, [running, paused])
        self.assertEqual(self.store.get_run(foreign_run)["status"], "running")

        for run_id in (running, paused):
            run = self.store.get_run(run_id)
            self.assertEqual(run["status"], "failed")
            self.assertEqual(run["error_code"], "process_interrupted")
            events = self.store.get_events(run_id)
            self.assertIn("research_interrupted", [event["event_type"] for event in events])

    async def test_cancel_is_terminal_and_does_not_schedule_pending_sources(self):
        urls = [
            "https://docs.python.org/",
            "https://docs.rs/",
            "https://modelcontextprotocol.io/",
        ]
        requested = []
        first_started = asyncio.Event()

        async def fetcher(url):
            requested.append(url)
            first_started.set()
            await asyncio.Event().wait()

        service = ResearchService(self.store, fetcher=fetcher, max_concurrent_sources=1)
        started = service.start_research(urls)
        run_id = started["run_id"]
        await asyncio.wait_for(first_started.wait(), timeout=1)

        await service.cancel_run(run_id)
        await service.cancel_run(run_id)

        self.assertEqual(requested, [urls[0]])
        self.assertEqual(service.get_run_status(run_id)["run"]["status"], "cancelled")
        result = service.get_run_result(run_id)
        self.assertTrue(result["available"])
        self.assertEqual(
            [source["status"] for source in result["sources"]],
            ["cancelled", "not_started", "not_started"],
        )


class ResearchNoLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ResearchEventStore(Path(self.temp.name) / "runs.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_start_without_event_loop_does_not_create_orphaned_run(self):
        service = ResearchService(self.store, fetcher=lambda url: None)
        with self.assertRaises(RuntimeError):
            service.start_research(["https://docs.python.org/"])
        self.assertEqual(self.store.list_recent_runs(), [])


if __name__ == "__main__":
    unittest.main()
