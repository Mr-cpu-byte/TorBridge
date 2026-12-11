# TorBridge 0.1 MVP Design

## Intent
TorBridge is a standalone local app and MCP tool bridge. Its first usable slice lets compatible local AI clients read technical documentation through a SOCKS5 proxy on the same device.

## Goals
- Local MCP STDIO server with read-only `tor_connection_status` and `tor_fetch_page`.
- Fetch allowlisted HTTP(S) technical documentation through a local SOCKS5 proxy.
- Provide a small cross-platform desktop dashboard and CLI.
- Provide provider configuration templates for Codex, Claude Desktop, Cursor, VS Code and Gemini API local function calling.
- Keep TorBridge independent from NEXUS.

## Non-goals for 0.1
- No system-wide traffic redirection, public relay, cloud-hosted MCP endpoint or onion-service access.
- No login, cookies, form submissions, uploads, downloads, browser automation or remote state changes.
- No iOS app or signed desktop installers in this first vertical slice.
- No Tor binary bundled or launched by the prototype.

## Approaches considered
1. Embed Arti directly into the first version. This is the long-term direction but adds native packaging complexity before the MCP contract is proven.
2. Require an existing local SOCKS5 service and build a Python/Tkinter MCP prototype. Selected for 0.1 because it is easy to test on Windows/macOS/Linux without shipping unverified Tor binaries.
3. Build only a remote cloud MCP server. Rejected because the primary app is local-first and a cloud service cannot directly use a user's localhost proxy without a secure relay.

## Architecture
Python package `torbridge` contains URL policy, SOCKS5 HTTP GET, MCP STDIO, CLI and Tkinter dashboard. Local STDIO is the integration contract. Cloud-only clients need a later authenticated relay or supported secure tunnel. Destination hostnames are sent to SOCKS5 for proxy-side DNS. Retrieved page text is untrusted data.

## Security constraints
- Allowlist technical documentation hosts.
- HTTP(S) standard ports only; reject IP literals, local/private hostnames, `.onion`, URL credentials and redirects.
- GET only; text response types only; 512 KiB body limit; 20,000-character returned text limit.
- Proxy endpoint must be loopback. Never expose SOCKS5 or MCP ports publicly.
- SOCKS5 reachability is not proof of Tor bootstrap.

## Platforms
Desktop CLI and Tkinter UI target Windows, macOS and Linux with Python 3.11+. iOS requires a native front end and separately verified Tor integration. Arti remains a candidate for later embedding; compatibility and iOS compilation must be verified.

## Acceptance criteria
- Unit tests pass on Python 3.11+.
- MCP STDIO responds to initialize and tools/list with valid JSON-RPC.
- A local fake SOCKS5 proxy proves domain-mode CONNECT and read-only GET behavior.
- Unsafe URL classes and non-loopback proxy settings are rejected.
- Documentation distinguishes proxy reachability from actual Tor bootstrap.
