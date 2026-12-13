# TorBridge 0.2 Dual Research Modes — Implementation Plan

> **For agentic workers:** Implement task-by-task with tests first. Do not begin implementation until the design is approved.

**Goal:** Add Autonomous Research and Assisted Research to TorBridge 0.2 on top of a verified, locally managed Tor Expert Bundle and a shared policy-enforcing research service.

**Architecture:** A single local service owns Tor lifecycle, policy decisions, approvals, run state and audit records. MCP and the desktop UI are adapters to that service. The two modes share read-only public-web fetching but differ in who can initiate and approve destinations.

**Tech Stack:** Existing Python project, MCP STDIO, SQLite, existing desktop UI toolkit, official Tor Expert Bundle.

**Spec:** `docs/superpowers/specs/2026-12-13-torbridge-02-dual-research-modes.md`

## Global Constraints

- Public-web research only; onion-service browsing is out of scope for this milestone.
- Read-only GET requests only.
- No login, form submission, upload, download, execution or remote file opening.
- Enforce all permissions in the local service, not only in prompts or UI.
- Tor SOCKS and control listeners remain loopback-only; control interface is authenticated.
- Verify official binary signatures before execution.
- Retrieved content is untrusted data.
- Never record hidden model reasoning or credentials.
- No claim of guaranteed anonymity, malware prevention or complete safety.

## Review Focus

- Redirect to a different host — must stop and require a new explicit decision; never follow silently.
- Private/local IP, unusual URL syntax or DNS rebinding — reject at the service boundary.
- Approval replay or changed parameters — reject as stale/mismatched.
- Oversized, binary or misleading content types — reject before extraction.
- Cancellation during an active request — stop scheduling and prevent retry.
- Prompt injection in retrieved content — must not change policy or tool permissions.

---

### Task 1: Policy and event data model

**Files:**
- Create: `src/torbridge/research_models.py`
- Create: `src/torbridge/research_policy.py`
- Create: `tests/test_research_models.py`
- Create: `tests/test_research_policy.py`

**Interfaces:**
- `ResearchMode`: `AUTONOMOUS` or `ASSISTED`.
- `RunState`: created, awaiting_approval, running, paused, cancelling, cancelled, completed, failed.
- `ApprovalState`: pending, approved, denied, expired, revoked, consumed.
- `ResearchAction`: run ID, action ID, normalized URL, GET method, content/byte limits and expiry.
- `PolicyDecision`: allow/deny plus stable reason code.

- [x] Write tests for allowed read-only actions and denied write methods.
- [x] Verify tests fail because the models/policy do not exist.
- [x] Implement typed models and deterministic policy checks.
- [x] Run targeted tests, then the complete existing test suite.
- [x] Commit task.

**Task 1 verification:** The branch files were mirrored locally and checked with `python -m compileall -q src tests` and `python -m unittest discover -s tests -v`; all 29 tests passed (14 new tests plus the 15 existing tests).

### Task 2: Approval lifecycle and audit store

**Files:**
- Create: `src/torbridge/approvals.py`
- Create: `src/torbridge/audit_store.py`
- Create: `tests/test_approvals.py`
- Create: `tests/test_audit_store.py`

**Interfaces:**
- `create_approval(action, expires_at) -> Approval`
- `decide_approval(approval_id, decision, actor) -> Approval`
- `consume_approval(approval_id, action) -> PolicyDecision`
- `append_event(event) -> None`
- `list_events(run_id) -> Sequence[AuditEvent]`

- [ ] Test one-time use, expiry, revocation, exact-parameter binding and changed URL rejection.
- [ ] Test redaction of cookies, credentials, API keys and authorization headers.
- [ ] Implement SQLite persistence and bounded retention.
- [ ] Run targeted and full tests.
- [ ] Commit task.

### Task 3: Shared research service and bounded fetch policy

**Files:**
- Create: `src/torbridge/research_service.py`
- Modify: `src/torbridge/socks5.py`
- Modify: `src/torbridge/mcp.py`
- Create: `tests/test_research_service.py`

**Interfaces:**
- `start_run(mode, scope, user_request) -> ResearchRun`
- `propose_action(run_id, url) -> ResearchAction`
- `execute_action(run_id, action_id, approval_id=None) -> ResearchResult`
- `control_run(run_id, command) -> ResearchRun`

- [ ] Test URL normalization, scheme restrictions, loopback/private/link-local address rejection, redirect rejection, response-size caps and content-type allowlist.
- [ ] Test that autonomous mode cannot widen its scope.
- [ ] Test that assisted mode cannot fetch a newly proposed destination without an exact, current approval.
- [ ] Implement bounded GET-only fetch orchestration through the existing SOCKS layer.
- [ ] Ensure retrieved content is passed as quoted/untrusted source data, never as instructions.
- [ ] Run targeted and full tests.
- [ ] Commit task.

### Task 4: Verified Tor Expert Bundle supervisor

**Files:**
- Create: `src/torbridge/tor_supervisor.py`
- Create: `src/torbridge/tor_release_manifest.py`
- Create: `tests/test_tor_supervisor.py`
- Create: `tests/test_tor_release_manifest.py`

**Interfaces:**
- `verify_release(artifact, manifest) -> VerificationResult`
- `start_tor(config) -> TorStatus`
- `get_tor_status() -> TorStatus`
- `stop_tor() -> None`

- [ ] Test manifest platform/architecture matching and signature-verification failure.
- [ ] Test missing, tampered, unsupported and outdated binaries.
- [ ] Implement process supervision and authenticated loopback control connection.
- [ ] Distinguish process-running, SOCKS-ready and bootstrapped states.
- [ ] Do not execute artifacts unless publisher signature verification succeeds.
- [ ] Run platform-specific tests and full suite.
- [ ] Commit task.

### Task 5: Desktop mode selector and approval workflow

**Files:**
- Modify: `src/torbridge/gui.py`
- Create: `src/torbridge/ui/research_views.py`
- Create: `tests/test_research_ui_state.py`

- [ ] Test state rendering for autonomous and assisted runs, pending approvals, denial and cancellation.
- [ ] Add explicit mode selector and mode-specific explanatory text.
- [ ] Add exact-destination approval preview for assisted mode.
- [ ] Show source provenance and observable events, not hidden model reasoning.
- [ ] Verify pause/cancel and approval decisions are reflected in the audit trail.
- [ ] Run UI tests and full suite.
- [ ] Commit task.

### Task 6: MCP adapter, docs and security verification

**Files:**
- Modify: `src/torbridge/mcp.py`
- Modify: `README.md`
- Create: `docs/security-model.md`
- Create: `tests/test_mcp_research_tools.py`

- [ ] Test MCP tools call the same policy-enforcing service as the desktop UI.
- [ ] Test prompt injection, approval replay, redirect escape, private-address targets, credential leakage and cancellation.
- [ ] Document mode differences, limitations and platform packaging/verification.
- [ ] Run complete test suite and platform CI.
- [ ] Review the final diff and report all unverified platform-specific behavior.
- [ ] Commit task.

## Completion gate

Do not merge or publish a release until the complete test suite passes, the supported OS packaging has been verified, and a security review has checked policy enforcement at the service boundary. A design document or passing unit tests alone do not prove the system safe.
