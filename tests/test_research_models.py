import unittest
from datetime import datetime, timedelta, timezone

from torbridge.research_models import (
    Approval, ApprovalState, AuditEvent, ResearchAction, ResearchMode,
    ResearchRun, RunState,
)


class ResearchModelTests(unittest.TestCase):
    def test_run_defaults_to_created_and_preserves_mode_and_scope(self):
        run = ResearchRun("run-1", ResearchMode.AUTONOMOUS, ("docs.python.org",))
        self.assertEqual(run.state, RunState.CREATED)
        self.assertEqual(run.scope_hosts, ("docs.python.org",))

    def test_action_rejects_naive_expiry(self):
        with self.assertRaises(ValueError):
            ResearchAction("run-1", "action-1", "https://docs.python.org/", expires_at=datetime.now())

    def test_action_rejects_non_positive_byte_limit(self):
        with self.assertRaises(ValueError):
            ResearchAction("run-1", "action-1", "https://docs.python.org/", max_bytes=0,
                           expires_at=datetime.now(timezone.utc) + timedelta(minutes=1))

    def test_approval_is_bound_to_one_run_and_action(self):
        approval = Approval("approval-1", "run-1", "action-1", "https://docs.python.org/",
                            expires_at=datetime.now(timezone.utc) + timedelta(minutes=1))
        self.assertEqual(approval.state, ApprovalState.PENDING)
        self.assertEqual(approval.method, "GET")

    def test_audit_event_has_utc_timestamp(self):
        event = AuditEvent("event-1", "run-1", "policy", "action_proposed")
        self.assertIsNotNone(event.timestamp.tzinfo)
        self.assertEqual(event.timestamp.utcoffset(), timedelta(0))
