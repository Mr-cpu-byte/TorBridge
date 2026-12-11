# TorBridge 0.3 — Managed Arti backend

**Status:** Proposed implementation design based on the user's request to expand TorBridge around the Arti fork.
**Date:** 2026-12-11

## Goal

Add a reliable, cross-platform Arti backend without replacing TorBridge's existing Python MCP server, research service, audit store or desktop UI. TorBridge must report the real Arti bootstrap state rather than treating a responding SOCKS port as proof that Tor is ready.

## User-visible result

The user can start and stop a locally managed Arti process, see separate process/RPC/bootstrap/SOCKS states, and receive a useful error when any layer is unavailable. The same status is visible to the desktop UI and MCP tools.

## Approaches considered

### A. Python-only RPC client

Use the experimental Python wrapper around Arti RPC.

- Advantage: fewer moving parts.
- Disadvantage: the Arti documentation labels this wrapper as experimental; it adds a second platform-sensitive FFI dependency to a Python app.
- Decision: rejected for the first reliable integration.

### B. Rust sidecar using the official Arti RPC client — selected

Keep Python as the application layer and add a small Rust sidecar that owns the Arti process and uses `arti-rpc-client-core`.

- Advantage: uses Tor Project's recommended RPC client library; isolates process and RPC failures from the Python MCP/UI process; allows a stable, versioned local protocol.
- Disadvantage: adds a Rust build and packaging matrix.
- Decision: selected because it gives a clear ownership boundary and the best testability across operating systems.

### C. Embed Arti directly into TorBridge's Rust sidecar

Link Arti crates into the sidecar instead of launching the Arti binary.

- Advantage: fewer child-process lifecycle concerns.
- Disadvantage: tighter coupling to Arti's Rust APIs, a larger binary and a more difficult upgrade/security review.
- Decision: deferred until the sidecar/RPC implementation is stable and a measured benefit justifies embedding.

## Existing baseline

- TorBridge currently runs Python 3.11+ and provides MCP STDIO, a desktop dashboard, a read-only SOCKS5 fetcher, and multi-source research.
- The current status tool checks only a SOCKS5 handshake. It explicitly does not prove that Tor has bootstrapped.
- The latest Arti mirror snapshot inspected is commit `5171ad26ce197260dbb0cfbed9e522355e22373d`, whose Cargo.lock identifies Arti 2.9.0 and `arti-rpc-client-core` 0.49.0.
- The Arti crate has an optional `rpc` Cargo feature. The Arti RPC getting-started guide documents enabling it at build time with `--features=rpc` and at runtime with `[rpc] enable = true`.
- The official RPC client crate provides `RpcConnBuilder` and platform-aware connect-point discovery.

## Architecture

The approved target layout and detailed platform rules are in `docs/architecture/arti-backend.md`.

Responsibility boundaries:

- **Python TorBridge:** UI, MCP tool contract, research orchestration, audit events, permissions and normalized status.
- **Rust torbridge-arti sidecar:** Arti child-process lifecycle, RPC connection, bootstrap status and a versioned local stdio protocol.
- **Arti:** Tor client process, SOCKS listener and RPC server.
- **Official release pipeline:** pins, verifies and packages the Arti executable and matching Rust components.

The sidecar must not open a public or LAN listener. The Python process communicates with it through a child-process stdio channel.

## State model

The application must expose distinct fields:

- `process_state`
- `rpc_state`
- `bootstrap_ready`
- `bootstrap_fraction` (approximate)
- `bootstrap_blocked_reason` (sanitized)
- `socks_state`
- `last_transition_at`
- `error_code`

A single `connected: true` field is insufficient and must not be used as the sole health signal.

## Tool and sidecar contracts

The first sidecar protocol is versioned JSON Lines:

- Request: `protocol_version`, `request_id`, `operation`, `arguments`.
- Response: `protocol_version`, `request_id`, `ok`, `result` or a typed `error`.
- stdout contains only protocol frames.
- stderr contains redacted diagnostic logs.
- Unknown protocol versions and operations fail closed.
- The sidecar accepts only a fixed operation set: `start`, `status`, `stop`, `version`, and `shutdown`. It does not accept arbitrary shell commands or arbitrary executable paths from an agent.

The Python MCP layer exposes user-level lifecycle controls, not raw RPC methods or process arguments.

## Test strategy

Use three layers:

1. **Pure unit tests:** state transitions, platform config, protocol validation, error normalization and path validation.
2. **Fake-process integration tests:** a deterministic fake Arti executable simulates startup, delayed RPC readiness, early exit, malformed status, authentication failure and shutdown. These tests run on Linux, macOS and Windows.
3. **Opt-in live smoke test:** a real, pinned Arti build checks process start, RPC status and SOCKS listener on a network where the user is authorized. It is not a required CI test because CI network reachability is nondeterministic.

Tests must not use a public Tor network to bypass network restrictions. No school-managed or otherwise restricted network is used as a test environment.

## Acceptance criteria

- The Python and Rust test matrices pass on Linux, macOS and Windows.
- The sidecar reports RPC-disabled separately from process-not-running.
- The status tool never reports fully ready on the basis of a SOCKS handshake alone.
- Child-process termination is bounded and reaped on all supported OSes.
- Windows cookie authentication and Unix/macOS socket permissions have explicit tests.
- A fake-Arti test proves the complete sidecar protocol without requiring internet access.
- The real-Arti smoke test is clearly separated from CI and records the exact Arti version used.
- Existing TorBridge allowlist, read-only behavior, local-only binding and audit redaction remain intact.

## Out of scope

- iOS support.
- Public remote relay or exposing a Tor control endpoint.
- Onion-service access, bridge configuration, pluggable transports or system-wide proxying.
- Arbitrary browsing outside the existing reviewed public-documentation policy.
- Provider-specific UI work unrelated to the Arti lifecycle.
