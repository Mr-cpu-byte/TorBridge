import unittest
from datetime import datetime, timedelta, timezone

from torbridge.research_models import Approval, ApprovalState, ResearchAction, ResearchMode
from torbridge.research_policy import evaluate_action


class ResearchPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.action = ResearchAction(
            "run-1", "action-1", "https://docs.python.org/3/library/",
            expires_at=self.now + timedelta(minutes=2),
        )

    def test_allows_autonomous_get_inside_explicit_scope(self):
        decision = evaluate_action(self.action, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("docs.python.org",), now=self.now)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason_code, "allowed")

    def test_denies_write_method_even_when_host_is_in_scope(self):
        action = ResearchAction("run-1", "action-2", self.action.url, method="POST",
                                expires_at=self.now + timedelta(minutes=2))
        decision = evaluate_action(action, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("docs.python.org",), now=self.now)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason_code, "method_not_allowed")

    def test_denies_autonomous_scope_expansion(self):
        decision = evaluate_action(self.action, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("docs.rs",), now=self.now)
        self.assertEqual(decision.reason_code, "outside_scope")

    def test_assisted_mode_requires_an_exact_approved_action(self):
        approval = Approval("approval-1", "run-1", "action-1", self.action.url,
                            state=ApprovalState.APPROVED,
                            expires_at=self.now + timedelta(minutes=1))
        decision = evaluate_action(self.action, ResearchMode.ASSISTED,
                                   approval=approval, now=self.now)
        self.assertTrue(decision.allowed)

    def test_assisted_approval_cannot_be_reused_for_another_url(self):
        approval = Approval("approval-1", "run-1", "action-1", self.action.url,
                            state=ApprovalState.APPROVED,
                            expires_at=self.now + timedelta(minutes=1))
        changed = ResearchAction("run-1", "action-1", "https://docs.python.org/3/",
                                 expires_at=self.action.expires_at)
        decision = evaluate_action(changed, ResearchMode.ASSISTED, approval=approval, now=self.now)
        self.assertEqual(decision.reason_code, "approval_mismatch")

    def test_denies_expired_action(self):
        expired = ResearchAction("run-1", "action-3", self.action.url, expires_at=self.now)
        decision = evaluate_action(expired, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("docs.python.org",), now=self.now)
        self.assertEqual(decision.reason_code, "action_expired")

    def test_normalizes_default_path_and_removes_fragment(self):
        action = ResearchAction("run-1", "action-5", "HTTPS://DOCS.PYTHON.ORG:443#top",
                                expires_at=self.now + timedelta(minutes=2))
        decision = evaluate_action(action, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("docs.python.org",), now=self.now)
        self.assertEqual(decision.normalized_url, "https://docs.python.org/")

    def test_rejects_overbroad_scope_suffix(self):
        decision = evaluate_action(self.action, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("org",), now=self.now)
        self.assertEqual(decision.reason_code, "outside_scope")

    def test_denies_non_allowlisted_destination(self):
        unsafe = ResearchAction("run-1", "action-4", "https://example.com/",
                                expires_at=self.now + timedelta(minutes=2))
        decision = evaluate_action(unsafe, ResearchMode.AUTONOMOUS,
                                   scope_hosts=("example.com",), now=self.now)
        self.assertEqual(decision.reason_code, "invalid_destination")
