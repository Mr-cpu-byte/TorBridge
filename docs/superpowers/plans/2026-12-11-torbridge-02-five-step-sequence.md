# TorBridge 0.2 — five-step implementation sequence

This plan is executed sequentially. A step is complete only after its targeted tests, full test suite, package build and cross-platform CI pass. Keep work on a feature branch; do not merge to main automatically.

## Global constraints

- Local listeners remain bound to loopback; never expose SOCKS, Tor ControlPort or MCP STDIO publicly.
- Keep research read-only: HTTP GET only, allowlisted public documentation hosts, bounded response sizes and timeouts.
- Do not add logins, forms, uploads, downloads, browser automation, write actions or onion-service support in this sequence.
- Retrieved page content is untrusted data and cannot modify tools, policy, permissions or system configuration.
- Do not store credentials, cookies, authorization headers or full fetched page bodies in the audit database.
- MCP Apps is progressive enhancement; text-only clients must keep working.
- Never display hidden model chain-of-thought. Show observable tool calls, source results, timestamps and status only.
- Do not use TorBridge to bypass school, workplace or other administrator network rules.
- Each step must be implemented test-first, with a failing regression test observed before production changes.

## Step 1 — Multi-source research

### Scope
- Accept 1–5 distinct agent-supplied URLs per run.
- Validate the entire URL list before scheduling any request.
- Fetch no more than two sources concurrently per run.
- Record independent start/completion/failure events per source.
- Return each source's title, URL, HTTP status, duration, byte count and bounded text.
- Represent all-success, partial-success and all-failed outcomes.
- Preserve the single-source compatibility entry point.

### Acceptance
- Invalid URL in any position rejects the whole batch before a run is created.
- Duplicate URLs are fetched only once.
- Concurrency limit is enforced.
- Cancellation affects only the selected run and its sources.
- Partial results remain available and failed sources expose only safe error classes.
- Full cross-platform CI passes.

Note: this first slice fetches URLs supplied by the agent. Query-based search-provider discovery is not claimed or silently simulated; it needs a separate reviewed search adapter.

## Step 2 — Pause, resume and cancel controls

### Scope
- Add explicit run states and state-transition validation.
- Pause prevents scheduling new source requests; in-flight requests may finish or be cancelled safely.
- Resume continues only remaining, not-yet-completed sources.
- Cancel is terminal and prevents retries.
- Log every user control action.
- Expose the controls in MCP tools and the live panel, with text-only fallback.
- Mark queued/running/paused tasks from a previous process as interrupted on startup; do not silently restart them.

### Acceptance
- Tests prove no new source begins after pause is acknowledged.
- Resume does not refetch completed sources.
- Cancel cannot stop the Tor process or another run.
- Repeated pause/resume/cancel requests are idempotent or return a clear state error.
- State survives app restart to the extent recorded in SQLite; active in-memory tasks recover as interrupted rather than silently restarting.
- Full Python CI passes on Windows, macOS and Linux.

## Step 3 — Managed Tor lifecycle

### Scope
- Add a Tor supervisor abstraction with start, stop, process health and bootstrap state.
- Use an official Tor Project distribution for the first managed implementation.
- Verify packaged binary integrity during installation/update; never download or execute an unverified binary at runtime.
- Bind SOCKS and control interfaces to loopback only; authenticate the control channel.
- Distinguish process-running, SOCKS-ready, bootstrapped, stopped and failed.
- Keep the existing externally managed SOCKS mode as an explicit compatibility option.
- For Arti, use the official RPC client library and keep the RPC endpoint local.

### Acceptance
- Unit tests cover process failure, timeout, restart, shutdown and malformed control responses.
- Integration tests use a controlled local fake process/control endpoint.
- No test or implementation binds a public interface.
- A real Tor integration smoke test is optional and must be explicitly labelled; a SOCKS handshake alone never proves Tor bootstrap.
- Windows, macOS and Linux packaging checks pass.

## Step 4 — Native desktop activity timeline

### Scope
- Connect the existing desktop UI to the same run/event service used by MCP.
- Show live status, source list, timestamps, previews, errors and run history.
- Add pause/resume/cancel controls and clear indication when the panel is disconnected.
- Render fetched text as text; do not inject remote HTML.
- Keep desktop UI separate from the MCP server process so UI failures do not terminate research.

### Acceptance
- UI tests cover event updates, partial completion, history, control actions and service disconnect/reconnect.
- The app remains usable when no Tor process is running.
- No event loop blocking during fetches.
- Desktop UI and MCP view show the same run IDs and event sequence.

## Step 5 — Provider adapters and compatibility

### Scope
- Publish one canonical MCP tool contract and provider-specific function schemas where MCP is unavailable.
- Keep provider adapters thin; all execution and permissions remain in the local TorBridge service.
- Add explicit capability negotiation and documented fallback behavior for each supported host.
- Do not claim embedded chat UI support unless the provider/client actually supports MCP Apps or a verified equivalent.
- No provider API key is required for TorBridge's local core; optional cloud provider calls remain separately configured.

### Acceptance
- Contract tests compare adapter schemas against the canonical tool definitions.
- Test supported text-only and UI-capable clients independently.
- Verify no adapter bypasses URL validation, audit logging, read-only policy or loopback boundaries.
- Publish a compatibility matrix with tested client versions and limitations.

## Execution ledger

| Step | Status | Evidence |
|---|---|---|
| 1. Multi-source research | Implemented; final cross-platform CI pending | PR #4 base; per-source events/results and validation tests |
| 2. Pause/resume/cancel | Implemented; cross-platform CI pending | research.py, MCP control tools, live panel buttons, tests/test_research_controls.py |
| 3. Managed Tor lifecycle | In progress | Arti status model, pinned RPC client adapter and Rust sidecar scaffold; process supervisor and real Arti launch still outstanding |
| 4. Native desktop activity timeline | Planned | Tkinter dashboard currently checks only SOCKS reachability |
| 5. Provider adapters | Planned | Existing provider templates need contract tests and compatibility verification |