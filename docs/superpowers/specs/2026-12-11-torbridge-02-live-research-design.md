# TorBridge 0.2 — Live Research, Audit Trail and Managed Tor

Status: Approved by user on 2026-12-11
Date: 2026-12-11

## Goal

Turn the 0.1 MCP connector into a local research workspace: the user can see what a connected AI agent is doing while it researches, inspect sources and intermediate results, pause/cancel the run, and connect through a Tor client managed by TorBridge.

## Current baseline inspected

- `src/torbridge/mcp.py`: two tools, status and one-page fetch, over MCP STDIO.
- `src/torbridge/socks5.py`: bounded, read-only HTTP GET through a local SOCKS5 proxy.
- `src/torbridge/gui.py`: small Tkinter proxy-status window.
- `pyproject.toml`: no runtime dependencies.
- The current proxy status is only a SOCKS5 handshake; it does not prove Tor bootstrap.

## Proposed user experience

TorBridge Desktop becomes a two-pane research workspace:

```text
+---------------------------------------------------------------+
| TorBridge   Tor: Connected / Bootstrapping / Disconnected     |
+--------------------------------+------------------------------+
| CHAT                           | LIVE RESEARCH                |
|                                |                              |
| User: Research this topic      | ● Agent started              |
|                                | ✓ Search query submitted     |
| Agent: I will compare sources. | ✓ Source opened              |
|                                | … Reading page               |
|                                |                              |
| Agent: Here is the summary.    | SOURCES                      |
|                                | [Title] domain · timestamp   |
|                                | [Title] domain · timestamp   |
+--------------------------------+------------------------------+
| Pause research   Cancel   Export report   Open event history  |
+---------------------------------------------------------------+
```

The right pane is a live event timeline, not hidden chain-of-thought. It shows observable actions and outputs: tool called, normalized query, requested URL/domain, connection state, source title, HTTP result, elapsed time, extracted text preview, errors, approvals, and cancellation. It must not display private model reasoning or internal hidden thoughts.

External chat clients that only support MCP tools receive tool results and source metadata in their own chat. A TorBridge live pane can only appear inside TorBridge Desktop or a provider client that explicitly supports a compatible UI extension; do not promise an embedded panel in every vendor's chat UI.


## Chat-embedded research window (MCP Apps)

Research confirmed that the official MCP Python SDK provides the MCP Apps extension. TorBridge will use this standard for clients that negotiate `io.modelcontextprotocol/ui` and the `text/html;profile=mcp-app` MIME type:

- A model-visible research-start tool returns a run ID and meaningful text immediately.
- The tool binds to a `ui://` HTML resource rendered by compatible hosts in a sandboxed iframe.
- The UI receives the initial run ID, then polls an app-only `research_run_status` tool for ordered event updates and source cards. Polling is bounded and stops when the run is complete, failed or cancelled.
- Pause/resume/cancel controls call app-only run-control tools. Server-side policy remains authoritative; the UI cannot expand host permissions.
- Text-only clients receive useful run status and results without the UI. TorBridge Desktop remains the fallback view.
- Use the official Python SDK's `Apps` extension and `client_supports_apps(ctx)`; do not hand-roll the extension handshake.
- Keep the UI self-contained, sandboxed, with no external scripts, no unnecessary browser permissions, and a restrictive resource CSP.

Official implementation references:
- Python SDK MCP Apps guide: https://py.sdk.modelcontextprotocol.io/advanced/apps/
- Python SDK Apps API: https://py.sdk.modelcontextprotocol.io/api/mcp/server/apps/
- MCP Apps overview: https://apps.extensions.modelcontextprotocol.io/api/documents/overview.html
- OpenAI MCP UI guidance: https://developers.openai.com/plugins/build/chatgpt-ui

The MCP Python SDK 2.3.0 is the latest stable release found during this implementation research (PyPI release history checked 2026-12-11). Pin the dependency to the stable 2.x line, excluding 3.x.

## Architecture

1. **Tor Supervisor**
   - Starts/stops the Tor client process owned by TorBridge.
   - Uses an official Tor Project distribution for the first managed implementation, with version and signature/hash verification during packaging.
   - Uses a loopback-only control endpoint with cookie authentication; never expose the control port publicly.
   - Reads the bootstrap phase from Tor's control protocol and distinguishes process-running, SOCKS-ready, Tor-bootstrapped, and failed states.
   - Keeps the SOCKS listener on loopback. No system-wide traffic redirection.

2. **Research Service**
   - A single local service owns Tor, tool execution, the audit database and run state.
   - MCP STDIO becomes an adapter to the local service, so the desktop UI and all MCP clients observe the same run state.
   - A local API is bound only to loopback and protected with a per-install random token. No unauthenticated LAN or public listener.
   - Research tools are read-only: search public pages, fetch public pages, extract readable text, and return source metadata.
   - Initial 0.2 excludes logins, form submission, uploads, downloads, browser automation, write actions and onion-service browsing. Focus on ordinary public web research through Tor.

3. **Event and audit store**
   - Append-only SQLite event table with run ID, event ID, timestamp, agent/client ID, event type, tool name, sanitized query, URL/domain, status, duration, byte count, source title, bounded preview, and error code.
   - Record the user's pause/cancel/approval actions as separate events.
   - Store no API keys, cookies, passwords, authorization headers or full browser profiles.
   - Retention controls and export/delete controls are visible to the user. Redact query values that may contain secrets.

4. **Desktop UI**
   - Two-pane workspace: conversation on the left, live research activity and source cards on the right.
   - Timeline updates while a tool runs; each source card opens the source in the system browser and shows whether it was fetched through TorBridge.
   - Filters for current run, all runs, errors and sources.
   - Pause, resume and cancel are explicit controls. Cancel stops the active research run, not the Tor daemon unless the user separately chooses Stop Tor.
   - A run history remains available after the chat closes.

## MCP tool contract for 0.2

- `tor_status`: process, SOCKS listener and Tor bootstrap state as distinct fields.
- `research_search`: read-only public-web search through the managed Tor connection; bounded result count and response size.
- `research_fetch`: read-only page fetch through Tor; no redirects, login or writes.
- `research_run_status`: inspect progress and source list for a run.
- `research_run_control`: pause/resume/cancel a run. Cancellation is scoped to the run ID and must not stop Tor itself.

All tool calls produce audit events. Search/fetch tools must not execute actions described by retrieved pages. Retrieved content is untrusted data and cannot modify tool permissions.

## Approval and safety state machine

- Read-only status/search/fetch: allowed only within the configured public-web policy; each action is logged.
- New host outside the current allowlist: show a clear permission request or apply the user's chosen host policy; never silently broaden scope.
- Pause: stop scheduling new fetches and let an in-flight bounded request finish or cancel it safely.
- Cancel: mark the run cancelled, abort in-flight requests where possible, and prevent automatic retries.
- Stop Tor: separate user action with confirmation if active runs depend on it.
- Relay/cloud exposure: not included in 0.2; later phase requires explicit opt-in, narrow tool scopes, authentication, rate limits and revocation.
- Denial, timeout or stale approval: fail closed and record the reason.

## Tor implementation choice

Use the Tor Project's supported Tor client distribution and control protocol for the first managed desktop integration. The official Arti documentation describes SOCKS proxy usage, but current Arti documentation says some Tor ControlPort features are not supported; its build guide also describes building from source rather than downloading a ready-made official binary. Therefore, do not base the first cross-platform managed lifecycle on Arti until the required lifecycle/status APIs and packaged binaries are verified. Keep a future Arti backend behind the same supervisor interface.

## Phases

### 0.2a — event model and run tracking
- Define typed research events and run states.
- Add SQLite audit/event store with redaction and retention.
- Instrument current MCP status/fetch calls.
- Add tests for ordering, persistence, redaction and cancellation.

### 0.2b — Tor process management
- Package verified Tor client binaries per desktop OS.
- Add start/stop supervision, loopback SOCKS and cookie-authenticated control connection.
- Display real bootstrap progress and distinguish it from SOCKS reachability.
- Test startup, timeout, restart, shutdown and missing-binary failures.

### 0.2c — research orchestration
- Add bounded search and multi-source fetch with a configurable concurrency limit.
- Emit events before/after every tool action.
- Add pause/cancel and source collection.
- Add tests for interrupted runs, tool failures and untrusted page instructions.

### 0.2d — live research panes (chat and desktop)
- Add an MCP Apps view for compatible MCP hosts using the official Python SDK extension.
- Use a model-visible start tool plus app-only status/control tools so the panel can poll a running research job.
- Preserve useful text-only responses for clients that do not support MCP Apps.
- Keep the native desktop pane as a fallback and run-history view.
- Replace the status-only window with a two-pane research workspace.
- Render live event timeline, source cards, previews and run history.
- Add pause/resume/cancel and export controls.
- Verify that the UI shows progress while a request is actually running.

### 0.2e — provider adapters
- Keep the existing MCP STDIO configuration path.
- Add a documented local-service bridge so external MCP clients and the desktop UI share event state.
- Use MCP Apps where a provider client explicitly supports the standard; otherwise show activity in TorBridge Desktop and return citations/results in the provider chat.

## Acceptance criteria

- TorBridge starts the managed Tor process on Windows, macOS and Linux, with signed/verified binaries and loopback-only listeners.
- UI shows a real Tor bootstrap percentage/state from the control interface, not a guessed SOCKS check.
- An MCP research run creates an ordered, persistent event trail visible live in the desktop pane.
- Every fetched source is shown with URL/domain, timestamp, status and preview.
- Pause and cancel work and are reflected in the audit log.
- Retrieved page content cannot issue tool commands or expand permissions.
- No credentials or control secrets appear in logs, exported reports or MCP responses.
- All unit/integration tests pass on Windows, macOS and Linux.
- iOS remains a separate native-client milestone; the desktop implementation must not be presented as iOS support.

## Explicit non-goals

- No hidden or unobservable agent activity.
- No recording of private chain-of-thought.
- No system-wide proxy/VPN mode.
- No public Tor control port or SOCKS port.
- No onion-service browsing in this first research milestone.
- No promise that every third-party provider chat can display TorBridge's custom live pane.
