import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from torbridge.research_models import (
    Approval, ApprovalState, ResearchAction, ResearchMode, ResearchRun, RunState,
)
from torbridge.research_store import ResearchStore


class ResearchStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = ResearchStore(Path(self.temp_dir.name) / "research.sqlite3")
        self.now = datetime.now(timezone.utc)
        self.action = ResearchAction(
            "run-1", "action-1", "https://docs.python.org/3/",
            expires_at=self.now + timedelta(minutes=2),
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def _assisted_running_store(self):
        run = ResearchRun("run-1", ResearchMode.ASSISTED)
        self.store.create_run(run)
        self.store.transition_run("run-1", RunState.AWAITING_APPROVAL)
        approval = Approval(
            "approval-1", "run-1", "action-1", self.action.url,
            expires_at=self.now + timedelta(minutes=1),
        )
        self.store.create_approval(approval)
        self.store.decide_approval("approval-1", True)
        self.store.transition_run("run-1", RunState.RUNNING)
        return approval

    def test_assisted_approval_is_consumed_once(self):
        self._assisted_running_store()
        first = self.store.authorize_action(self.action, "approval-1", now=self.now)
        second = self.store.authorize_action(self.action, "approval-1", now=self.now)
        self.assertTrue(first.allowed)
        self.assertFalse(second.allowed)
        self.assertEqual(second.reason_code, "action_already_authorized")

    def test_concurrent_authorization_consumes_an_approval_only_once(self):
        self._assisted_running_store()
        with ThreadPoolExecutor(max_workers=2) as executor:
            decisions = list(executor.map(
                lambda _: self.store.authorize_action(self.action, "approval-1", now=self.now),
                range(2),
            ))
        self.assertEqual(sum(decision.allowed for decision in decisions), 1)
        self.assertTrue(any(not decision.allowed for decision in decisions))

    def test_decision_requires_a_boolean(self):
        self._assisted_running_store()
        with self.assertRaises(ValueError):
            self.store.decide_approval("approval-1", "false")

    def test_approval_cannot_be_used_after_run_is_paused(self):
        self._assisted_running_store()
        self.store.transition_run("run-1", RunState.PAUSED)
        decision = self.store.authorize_action(self.action, "approval-1", now=self.now)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason_code, "run_not_running")

    def test_consumed_approval_cannot_be_changed(self):
        self._assisted_running_store()
        with self.assertRaises(ValueError):
            self.store.decide_approval("approval-1", False)

    def test_assisted_run_requires_a_new_approval_for_the_next_action(self):
        self._assisted_running_store()
        self.assertTrue(self.store.authorize_action(self.action, "approval-1", now=self.now).allowed)
        self.store.transition_run("run-1", RunState.AWAITING_APPROVAL)
        next_action = ResearchAction(
            "run-1", "action-2", "https://docs.python.org/3/library/",
            expires_at=self.now + timedelta(minutes=2),
        )
        next_approval = Approval(
            "approval-2", "run-1", "action-2", next_action.url,
            expires_at=self.now + timedelta(minutes=1),
        )
        self.store.create_approval(next_approval)
        self.store.decide_approval("approval-2", True)
        self.store.transition_run("run-1", RunState.RUNNING)
        self.assertTrue(self.store.authorize_action(next_action, "approval-2", now=self.now).allowed)

    def test_assisted_run_cannot_start_without_an_approval_phase(self):
        self.store.create_run(ResearchRun("run-1", ResearchMode.ASSISTED))
        with self.assertRaises(ValueError):
            self.store.transition_run("run-1", RunState.RUNNING)

    def test_autonomous_action_is_also_single_use(self):
        run = ResearchRun(
            "run-1", ResearchMode.AUTONOMOUS, ("docs.python.org",)
        )
        self.store.create_run(run)
        self.store.transition_run("run-1", RunState.RUNNING)
        self.assertTrue(self.store.authorize_action(self.action, now=self.now).allowed)
        repeated = self.store.authorize_action(self.action, now=self.now)
        self.assertEqual(repeated.reason_code, "action_already_authorized")

    def test_terminal_run_cannot_be_resumed(self):
        self.store.create_run(ResearchRun("run-1", ResearchMode.AUTONOMOUS))
        self.store.transition_run("run-1", RunState.CANCELLED)
        with self.assertRaises(ValueError):
            self.store.transition_run("run-1", RunState.RUNNING)

    def test_scope_storage_cannot_split_a_malformed_host_into_a_new_permission(self):
        run = ResearchRun(
            "run-1", ResearchMode.AUTONOMOUS,
            ("docs.python.org\\ngithub.com",),
        )
        self.store.create_run(run)
        restored = self.store.get_run("run-1")
        self.assertEqual(restored.scope_hosts, ("docs.python.org\\ngithub.com",))
        self.store.transition_run("run-1", RunState.RUNNING)
        github_action = ResearchAction(
            "run-1", "github-action", "https://github.com/",
            expires_at=self.now + timedelta(minutes=2),
        )
        decision = self.store.authorize_action(github_action, now=self.now)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason_code, "outside_scope")

    def test_new_run_must_start_created(self):
        run = ResearchRun(
            "run-1", ResearchMode.AUTONOMOUS, state=RunState.RUNNING
        )
        with self.assertRaises(ValueError):
            self.store.create_run(run)


if __name__ == "__main__":
    unittest.main()
