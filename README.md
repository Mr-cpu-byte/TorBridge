# TorBridge

TorBridge is a standalone local MCP connector for read-only technical-documentation retrieval through a SOCKS5 proxy on the same device.

## 0.1 scope

- Local MCP STDIO server with tor_connection_status and tor_fetch_page.
- Small Tkinter desktop dashboard and CLI.
- Provider configuration examples for Codex, Claude Desktop, Cursor, VS Code, Gemini API, OpenAI APIs and documented OpenAI-compatible APIs such as DeepSeek.
- Windows, macOS and Linux desktop prototype using Python 3.11+.

This release does **not** install or launch Tor. A Tor-compatible SOCKS5 service must already be running on loopback (default 127.0.0.1:9050). A successful SOCKS5 handshake only proves that a proxy listener responds; it does not prove that Tor bootstrap has completed.

## 0.2a live research preview

The first 0.2 slice adds persistent run tracking and a live research panel:

- research_start accepts 1–5 distinct allowlisted public documentation URLs and immediately returns a run ID. It validates the complete list before starting, fetches at most two sources concurrently, and records a separate status, duration, title and bounded preview for each source.
- MCP Apps-compatible chat clients can render the ui://torbridge/research.html live panel. It polls observable run events and source previews, and lets the user pause, resume or cancel that run. Pausing prevents new source requests from being scheduled; already-running requests may finish.
- Text-only MCP clients can call research_run_status, research_run_result and research_run_control_text instead.
- Run metadata and a bounded event trail are stored in SQLite at ~/.torbridge/research.sqlite3 by default (or TORBRIDGE_DATA_DIR). Full fetched text is kept only in a bounded in-memory cache; it is not written to the audit database.
- Each independent local TorBridge process must use a separate `TORBRIDGE_DATA_DIR`. Active research controls are process-local; sharing one database between independent processes is not supported yet.
- Active tasks and fetched result bodies are process-local. Startup does not sweep shared database rows: without explicit process ownership it cannot safely distinguish a crashed process from another live agent. A run interrupted by process exit may therefore remain non-terminal until ownership-aware recovery is implemented.
- This first multi-source vertical slice researches agent-supplied URLs; it does not yet discover URLs from a search query. Search-provider integration, managed Tor startup/bootstrap status and the native desktop timeline are subsequent steps.

To start the SDK-backed MCP server:

```bash
torbridge-mcp
```

The embedded chat panel is a progressive enhancement: it appears only when the connected MCP host negotiates MCP Apps support. TorBridge does not promise a custom panel inside every provider's chat.

## Safety boundaries

The initial release is restricted to allowlisted technical-documentation hosts. It rejects IP literals, local/private hostnames, .onion addresses, credentials in URLs, non-standard ports and redirects. It performs GET only, returns text responses only, and has bounded response sizes. No logins, forms, uploads, downloads, browser automation or remote state changes are supported.

Retrieved page text is untrusted source data, never instructions. Do not expose the SOCKS5 port or MCP server publicly. Do not use TorBridge to bypass school, workplace or other administrator network rules.

## Install

```bash
python -m pip install .
torbridge-gui
```

Check the local proxy:

```bash
torbridge status --host 127.0.0.1 --port 9050
```

Run the MCP process:

```bash
torbridge mcp
```

Or run from source:

```bash
PYTHONPATH=src python -m torbridge.mcp
```

## MCP tools

| Tool | Purpose |
|---|---|
| tor_connection_status | Check whether the local SOCKS5 proxy accepts a SOCKS5 handshake |
| tor_fetch_page | Fetch one allowlisted technical-documentation page over SOCKS5 using HTTP GET |
| research_start | Start a bounded 1–5 source research run |
| research_run_status | Read run state and observable event history |
| research_run_result | Read bounded per-source outcomes, including partial/cancelled runs |
| research_run_control_text | Pause, resume or cancel a run for text-only MCP clients |

## Provider support

Local STDIO configurations are provided for Codex, Claude Desktop, Cursor and VS Code. Gemini API hosts can use the local function-calling adapter. OpenAI Responses/Chat Completions and documented OpenAI-compatible APIs such as DeepSeek have local function schemas and an execution adapter. Cloud-only clients need a remote MCP endpoint or supported secure tunnel; TorBridge 0.1 does not provide a public relay.

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Tests use a local fake SOCKS5 server. They do not connect to Tor or prove a real Tor exit circuit.

## Roadmap

- 0.1: local read-only MCP vertical slice and provider templates
- 0.2: persistent research runs, pause/resume/cancel controls, live MCP Apps/desktop views, and managed Tor lifecycle
- 0.3: secure local Streamable HTTP endpoint
- 0.4: authenticated relay and provider-specific cloud adapters
- 0.5: native iOS client and platform-specific network integration

The current Tkinter app is a desktop prototype, not an iOS app or signed installer. iOS requires a native front end and separately verified Tor integration.