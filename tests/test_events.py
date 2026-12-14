import sqlite3
import tempfile
import unittest
from pathlib import Path

from torbridge.events import ResearchEventStore


class ResearchEventStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "events.sqlite3"
        self.store = ResearchEventStore(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_create_run_records_initial_event(self):
        run_id = self.store.create_run("agent-a")
        run = self.store.get_run(run_id)
        events = self.store.get_events(run_id)
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["client_id"], "agent-a")
        self.assertEqual(events[0]["event_type"], "run_created")

    def test_events_are_ordered_and_persist_across_instances(self):
        run_id = self.store.create_run()
        first = self.store.append_event(run_id, "fetch_started", tool="tor_fetch_page")
        second = self.store.append_event(run_id, "fetch_completed", status="200")
        reopened = ResearchEventStore(self.db)
        events = reopened.get_events(run_id)
        self.assertLess(first, second)
        self.assertEqual([e["event_id"] for e in events], sorted(e["event_id"] for e in events))
        self.assertEqual(events[-1]["event_type"], "fetch_completed")

    def test_unknown_run_returns_none_and_rejects_events(self):
        self.assertIsNone(self.store.get_run("missing"))
        with self.assertRaises(ValueError):
            self.store.append_event("missing", "fetch_started")

    def test_event_limit_is_bounded(self):
        run_id = self.store.create_run()
        for index in range(5):
            self.store.append_event(run_id, f"event_{index}")
        self.assertEqual(len(self.store.get_events(run_id, limit=2)), 2)
        with self.assertRaises(ValueError):
            self.store.get_events(run_id, limit=501)

    def test_preview_is_truncated_and_secrets_are_redacted(self):
        run_id = self.store.create_run()
        self.store.append_event(
            run_id, "query_submitted", query="token=supersecret&topic=docs",
            url="https://docs.python.org/?api%5Fkey=abc123&section=asyncio#access%5Ftoken%3Dfragmentsecret",
            preview="x" * 500,
        )
        event = self.store.get_events(run_id)[-1]
        self.assertNotIn("supersecret", event["query"])
        self.assertNotIn("abc123", event["url"])
        self.assertNotIn("fragmentsecret", event["url"])
        self.assertIn("[REDACTED]", event["query"])
        self.assertLessEqual(len(event["preview"]), 300)

    def test_database_connections_are_closed_after_each_operation(self):
        class TrackingStore(ResearchEventStore):
            def __init__(self, path):
                self.connections = []
                super().__init__(path)

            def _connect(self):
                connection = super()._connect()
                self.connections.append(connection)
                return connection

        store = TrackingStore(self.db)
        store.create_run()
        for connection in store.connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")


    def test_run_status_transitions_are_validated_and_idempotent(self):
        run_id = self.store.create_run()
        self.store.set_run_status(run_id, "running")
        self.store.set_run_status(run_id, "running")
        self.assertEqual(
            sum(event["event_type"] == "run_status_changed" for event in self.store.get_events(run_id)),
            1,
        )
        self.store.set_run_status(run_id, "paused")
        self.store.set_run_status(run_id, "running")
        self.store.set_run_status(run_id, "partial")
        with self.assertRaises(ValueError):
            self.store.set_run_status(run_id, "running")

    def test_queued_run_cannot_skip_directly_to_completed(self):
        run_id = self.store.create_run()
        with self.assertRaises(ValueError):
            self.store.set_run_status(run_id, "completed")


    def test_control_request_round_trip_and_single_claim(self):
        run_id = self.store.create_run()
        self.store.set_run_status(run_id, "running")
        request_id = self.store.queue_control_request(run_id, "pause")

        self.assertEqual(self.store.get_control_request(request_id)["status"], "pending")
        claimed = self.store.claim_control_requests()
        self.assertEqual([item["request_id"] for item in claimed], [request_id])
        self.assertEqual(self.store.get_control_request(request_id)["status"], "processing")
        self.assertEqual(self.store.claim_control_requests(), [])

        self.store.complete_control_request(request_id, status="completed")
        self.assertEqual(self.store.get_control_request(request_id)["status"], "completed")

    def test_pending_control_request_query_tracks_pending_state(self):
        run_id = self.store.create_run()
        self.store.set_run_status(run_id, "running")
        request_id = self.store.queue_control_request(run_id, "pause")
        self.assertTrue(self.store.has_pending_control_requests())

        self.store.claim_control_requests()
        self.assertFalse(self.store.has_pending_control_requests())
        self.store.complete_control_request(request_id, status="completed")
        self.assertFalse(self.store.has_pending_control_requests())

    def test_control_requests_are_claimed_only_for_locally_owned_runs(self):
        local_run = self.store.create_run("local")
        other_run = self.store.create_run("other")
        self.store.set_run_status(local_run, "running")
        self.store.set_run_status(other_run, "running")
        local_request = self.store.queue_control_request(local_run, "pause")
        other_request = self.store.queue_control_request(other_run, "pause")

        claimed = self.store.claim_control_requests(run_ids=[local_run])
        self.assertEqual([item["request_id"] for item in claimed], [local_request])
        self.assertEqual(self.store.get_control_request(other_request)["status"], "pending")
        self.assertTrue(self.store.has_pending_control_requests(run_ids=[other_run]))
        self.assertFalse(self.store.has_pending_control_requests(run_ids=[local_run]))

    def test_shutdown_fails_unfinished_control_requests_only_for_owned_runs(self):
        owned_run = self.store.create_run("owned")
        foreign_run = self.store.create_run("foreign")
        for run_id in (owned_run, foreign_run):
            self.store.set_run_status(run_id, "running")

        pending_id = self.store.queue_control_request(owned_run, "pause")
        processing_id = self.store.queue_control_request(owned_run, "cancel")
        foreign_id = self.store.queue_control_request(foreign_run, "pause")
        self.store.claim_control_requests(run_ids=[owned_run], limit=1)

        failed_count = self.store.fail_unfinished_control_requests(
            [owned_run],
            error_code="process_shutdown",
        )

        self.assertEqual(failed_count, 2)
        for request_id in (pending_id, processing_id):
            request = self.store.get_control_request(request_id)
            self.assertEqual(request["status"], "failed")
            self.assertEqual(request["error_code"], "process_shutdown")
        self.assertEqual(self.store.get_control_request(foreign_id)["status"], "pending")


    def test_control_request_rejects_invalid_action_and_terminal_run(self):
        run_id = self.store.create_run()
        with self.assertRaises(ValueError):
            self.store.queue_control_request(run_id, "start")

        self.store.set_run_status(run_id, "running")
        self.store.set_run_status(run_id, "completed")
        with self.assertRaises(ValueError):
            self.store.queue_control_request(run_id, "pause")

    def test_list_recent_runs_returns_run_metadata(self):
        run_id = self.store.create_run("desktop-agent")
        runs = self.store.list_recent_runs(limit=10)
        self.assertEqual(runs[0]["run_id"], run_id)
        self.assertEqual(runs[0]["client_id"], "desktop-agent")

    def test_run_status_is_validated(self):
        run_id = self.store.create_run()
        with self.assertRaises(ValueError):
            self.store.set_run_status(run_id, "doing-something-unknown")
        self.store.set_run_status(run_id, "running")
        self.assertEqual(self.store.get_run(run_id)["status"], "running")
        self.store.set_run_status(run_id, "partial")
        self.assertEqual(self.store.get_run(run_id)["status"], "partial")


if __name__ == "__main__":
    unittest.main()
