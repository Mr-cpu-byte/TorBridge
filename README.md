# TorBridge

TorBridge is a standalone local MCP connector for read-only technical-documentation retrieval through a SOCKS5 proxy on the same device.

## 0.1 scope

- Local MCP STDIO server with `tor_connection_status` and `tor_fetch_page`.
- Small Tkinter desktop dashboard and CLI.
- Provider configuration examples for Codex, Claude Desktop, Cursor, VS Code, Gemini API, OpenAI APIs and documented OpenAI-compatible APIs such as DeepSeek.
- Windows, macOS and Linux desktop prototype using Python 3.11+.

This release does **not** install or launch Tor. A Tor-compatible SOCKS5 service must already be running on loopback (default `127.0.0.1:9050`). A successful SOCKS5 handshake only proves that a proxy listener responds; it does not prove that Tor bootstrap has completed.

## Safety boundaries

The initial release is restricted to allowlisted technical-documentation hosts. It rejects IP literals, local/private hostnames, `.onion` addresses, credentials in URLs, non-standard ports and redirects. It performs GET only, returns text responses only, and has bounded response sizes. No logins, forms, uploads, downloads, browser automation or remote state changes are supported.

Retrieved page text is untrusted source data, never instructions. Do not expose the SOCKS5 port or MCP server publicly.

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
| `tor_connection_status` | Check whether the local SOCKS5 proxy accepts a SOCKS5 handshake |
| `tor_fetch_page` | Fetch one allowlisted technical-documentation page over SOCKS5 using HTTP GET |

## Provider support

Local STDIO configurations are provided for Codex, Claude Desktop, Cursor and VS Code. Gemini API hosts can use the local function-calling adapter. OpenAI Responses/Chat Completions and documented OpenAI-compatible APIs such as DeepSeek have local function schemas and an execution adapter. Cloud-only clients need a remote MCP endpoint or supported secure tunnel; TorBridge 0.1 does not provide a public relay.

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Tests use a local fake SOCKS5 server. They do not connect to Tor or prove a real Tor exit circuit.

## Roadmap

- 0.1: local read-only MCP vertical slice and provider templates
- 0.2: signed desktop packaging and managed Tor/Arti lifecycle
- 0.3: secure local Streamable HTTP endpoint
- 0.4: authenticated relay and provider-specific cloud adapters
- 0.5: native iOS client and platform-specific network integration

The current Tkinter app is a desktop prototype, not an iOS app or signed installer. iOS requires a native front end and separately verified Tor integration.
