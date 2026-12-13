# TorBridge Live Research Chat UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add persistent, observable research runs and an embedded live activity window in MCP Apps-compatible chats, while keeping text-only MCP clients functional.

**Architecture:** Add a small SQLite-backed run/event service as the source of truth. Move the custom hand-written MCP JSON-RPC server to the official MCP Python SDK 2.x so TorBridge can use its official Apps extension. A model-visible start tool launches a bounded background fetch and returns a run ID; the embedded UI polls status/events through normal MCP tool calls. The existing Tkinter app remains a fallback and will be connected to the same event service in a later task.

**Tech Stack:** Python 3.11+, SQLite (stdlib), official MCP Python SDK 2.3.x, MCP Apps HTML/JavaScript resource, unittest.

**Spec:** `docs/superpowers/specs/2026-12-11-torbridge-02-live-research-design.md`

## Global Constraints

- Keep all network listeners loopback-only; do not expose a public MCP, SOCKS or control endpoint.
- Research remains read-only and uses the existing URL safety policy and bounded SOCKS5 HTTP GET.
- Do not add login, form, upload, download, browser automation, write actions or onion-service support.
- Retrieved page content is untrusted data and must never be treated as tool instructions.
- Do not store credentials, cookies, authorization headers or full fetched page bodies in the audit database.
- Redact likely secrets from logged queries and bound source previews.
- MCP Apps is progressive enhancement: every UI-bound tool must return useful text when UI is unsupported.
- Use the official Python SDK Apps extension; do not hand-roll MCP Apps protocol negotiation.
- Use dependency constraint `mcp>=2.3.0,<3`; keep Python minimum at 3.11.
- Do not claim that all third-party chat clients support embedded UI; capability negotiation determines whether the panel is shown.

## Review Focus

- Malformed, oversized or secret-bearing URLs must be rejected or redacted before persistence.
- A task that fails or is cancelled must leave a final run state and an auditable event.
- A client without MCP Apps support must still receive a useful text result.
- UI polling must stop on terminal state and must not run indefinitely.
- Untrusted fetched page text must be rendered as text, never inserted as executable HTML.
- SQLite errors or corrupted state must fail closed without losing the user's ability to inspect the error.

---

### Task 1: Persistent research run and event store

**Files:**
- Create: `src/torbridge/events.py`
- Test: `tests/test_events.py`

**Interfaces:**
- Produces `ResearchEventStore(database_path)`.
- Produces `create_run(client_id: str | None = None) -> str`.
- Produces `append_event(run_id: str, event_type: str, *, tool: str | None = None, query: str | None = None, url: str | None = None, status: str | None = None, duration_ms: int | None = None, byte_count: int | None = None, title: str | None = None, preview: str | None = None, error_code: str | None = None) -> int`.
- Produces `set_run_status(run_id: str, status: str) -> None`, `get_run(run_id: str) -> dict | None`, and `get_events(run_id: str, after_event_id: int = 0, limit: int = 100) -> list[dict]`.
- Event IDs are monotonically increasing within the database; timestamps are UTC ISO-8601 strings.

- [ ] **Step 1: Write failing tests** for run creation, ordered event retrieval, persistence across store instances, unknown run handling, bounded event limits, preview truncation and secret redaction.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m unittest tests.test_events -v`.
  **Expected:** tests fail because `events.py` does not yet exist.
- [ ] **Step 3: Implement** the SQLite schema and the smallest store API that passes the tests. Use parameterized SQL and explicit transactions.
- [ ] **Step 4: Run** `PYTHONPATH=src python -m unittest tests.test_events -v`.
  **Expected:** all event-store tests pass.
- [ ] **Step 5: Run the full suite** with `PYTHONPATH=src python -m unittest discover -s tests -v`.
  **Expected:** all existing and new tests pass.
- [ ] **Step 6: Commit** as `feat: add persistent research event store`.

### Task 2: Official MCP SDK server and background run lifecycle

**Files:**
- Modify: `pyproject.toml`
- Modify: `src/torbridge/mcp.py`
- Create: `src/torbridge/research.py`
- Create: `tests/test_research.py`
- Create: `tests/test_mcp_apps.py`

**Interfaces:**
- `ResearchService(store, fetcher)` owns active run tasks and uses the event store.
- `start_fetch(url: str, client_id: str | None = None) -> dict` returns immediately with `run_id` and `status`.
- `get_run_status(run_id: str, after_event_id: int = 0) -> dict` returns run metadata and ordered events.
- `cancel_run(run_id: str) -> dict` cancels only the named run; it never stops the Tor/SOCKS process.
- The MCP server is built with `MCPServer(..., extensions=[apps])` and runs over stdio by default.
- Bind the start tool to `ui://torbridge/research.html`; expose status and control tools to the UI using the Apps extension. Keep a meaningful plain-text response for clients without Apps support.

- [ ] **Step 1: Write failing tests** for asynchronous run start, success/failure terminal states, event creation around a fetch, run-scoped cancellation, unknown run IDs and useful text-only tool output.
- [ ] **Step 2: Run** `PYTHONPATH=src python -m unittest tests.test_research tests.test_mcp_apps -v`.
  **Expected:** tests fail because the research service and SDK server integration do not exist.
- [ ] **Step 3: Add** `mcp>=2.3.0,<3` to project dependencies and implement the research service using the existing bounded `socks5_http_get` and URL policy. Do not broaden the current allowlist.
- [ ] **Step 4: Register** MCP tools through the official SDK. Use the official `Apps` extension and `client_supports_apps(ctx)`; the embedded panel polls the app-only status/control tools with `app.callServerTool()`.
- [ ] **Step 5: Add** `ui://torbridge/research.html` as a self-contained sandboxed UI. Render all remote titles, URLs and previews with text APIs (never `innerHTML`). Poll at a bounded interval and stop on completed, failed or cancelled state.
- [ ] **Step 6: Run targeted tests** with `PYTHONPATH=src python -m unittest tests.test_research tests.test_mcp_apps -v`.
  **Expected:** all research lifecycle and MCP integration tests pass.
- [ ] **Step 7: Run the full suite** with `PYTHONPATH=src python -m unittest discover -s tests -v`.
  **Expected:** all tests pass, including the existing SOCKS5 and safety tests.
- [ ] **Step 8: Commit** as `feat: add MCP Apps live research panel`.

### Task 3: Documentation and compatibility checks

**Files:**
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-12-11-torbridge-02-live-research-design.md`
- Modify: `.github/workflows/ci.yml` (only if needed to install project dependencies before tests)

- [ ] **Step 1: Document** MCP Apps-compatible chat display, text-only fallback, the new research tools, run IDs and current limitations.
- [ ] **Step 2: Document** that this first vertical slice tracks one bounded public-page fetch; multi-source search, managed Tor lifecycle and full desktop timeline remain subsequent 0.2 tasks.
- [ ] **Step 3: Run** the full unit suite and build the package.
  **Expected:** tests pass and package metadata resolves the pinned stable SDK range.
- [ ] **Step 4: Commit** as `docs: document live research chat UI`.

---

## Implementation notes and sources

- Official Python SDK MCP Apps guide: https://py.sdk.modelcontextprotocol.io/advanced/apps/
- Official Python SDK Apps API: https://py.sdk.modelcontextprotocol.io/api/mcp/server/apps/
- MCP Apps overview and sandbox model: https://apps.extensions.modelcontextprotocol.io/api/documents/overview.html
- OpenAI guidance on custom chat UI: https://developers.openai.com/plugins/build/chatgpt-ui
- MCP Python SDK package/release history: https://pypi.org/project/mcp/
- Tor bootstrap control protocol: https://spec.torproject.org/control-spec/commands.html

The Python SDK documents `Apps`, `@apps.tool(resource_uri=...)`, `add_html_resource()`, `client_supports_apps(ctx)`, and `MCPServer(..., extensions=[apps])`. The chat host, not TorBridge, renders the HTML resource in a sandboxed iframe. The UI can request fresh run data with `app.callServerTool()`; the model still receives the tool's text result.
