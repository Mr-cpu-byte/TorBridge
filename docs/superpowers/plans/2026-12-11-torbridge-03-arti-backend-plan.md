# TorBridge 0.3 — Arti backend implementation plan

> Execute on a feature branch. Do not merge to `main` automatically.

**Goal:** Add a managed Arti backend behind TorBridge's existing Python interface, using an isolated Rust sidecar and the official Arti RPC client.

**Spec:** `docs/superpowers/specs/2026-12-11-torbridge-03-arti-backend-design.md`
**Architecture:** `docs/architecture/arti-backend.md`

## Global constraints

- No public or LAN listeners for SOCKS, RPC or sidecar communication.
- Do not use system-wide routing.
- Keep existing allowlist and read-only fetch behavior.
- Do not add onion-service, login, form, upload, download or write capabilities.
- Do not test by bypassing school/workplace/network administrator restrictions.
- Never claim Tor is ready based only on a process check or SOCKS handshake.
- Do not download or execute unverified Arti binaries at runtime.
- Every task is test-first. Each task must include a failing test or an explicit reason why a documentation-only task has no executable test.

## Task 1 — Lock the Arti contract and compatibility baseline

- [ ] Record the exact official Arti release/tag and matching `arti-rpc-client-core` version.
- [ ] Confirm the `rpc` build feature and `[rpc] enable = true` runtime setting from the pinned source.
- [ ] Add Python tests for the normalized lifecycle state model before implementation.
- [ ] Add contract fixtures for RPC status payloads: ready, bootstrapping, blocked and malformed.
- [ ] Acceptance: no test equates SOCKS reachability with bootstrap readiness.

## Task 2 — Add a Rust workspace and cross-platform CI

- [ ] Add a root Cargo workspace with `crates/torbridge-arti`.
- [ ] Pin the sidecar's Rust toolchain baseline and Arti RPC client dependency.
- [ ] Add Rust CI for `ubuntu-latest`, `macos-latest` and `windows-latest`.
- [ ] Run `cargo fmt --check`, `cargo clippy --all-targets --all-features -- -D warnings`, and `cargo test`.
- [ ] Keep the existing Python 3.11/3.12/3.13 OS matrix unchanged.
- [ ] Acceptance: both language matrices execute independently and report their platform/version.

## Task 3 — Implement the sidecar protocol

- [ ] Define versioned JSONL request/response structs.
- [ ] Reserve stdout for protocol messages and stderr for redacted logs.
- [ ] Reject unknown versions, operations, malformed frames and oversized input.
- [ ] Add tests for multiple requests in one process, request ID matching, malformed JSON and clean EOF.
- [ ] Acceptance: the protocol works identically on Linux, macOS and Windows without opening a network listener.

## Task 4 — Implement Arti process supervision

- [ ] Add executable selection from an application-managed, verified package location.
- [ ] Spawn only the selected Arti executable; do not accept arbitrary agent-supplied commands.
- [ ] Capture output streams independently.
- [ ] Add bounded startup, health and shutdown deadlines.
- [ ] Detect early exit, restart conflicts and orphaned children.
- [ ] Gracefully stop first, force-stop only after timeout, then always reap the child.
- [ ] Add fake-process tests for missing binary, early exit, slow start, timeout, restart, stop and kill.
- [ ] Acceptance: no orphan process remains after any tested failure path.

## Task 5 — Implement the official Arti RPC adapter

- [ ] Connect through `arti-rpc-client-core` and its supported connect-point discovery.
- [ ] Use the platform-specific default connection behavior; do not hard-code one socket transport for every OS.
- [ ] Distinguish RPC disabled, endpoint absent, cookie unavailable, authentication rejected and RPC protocol error.
- [ ] Query the default client and `arti:get_client_status`.
- [ ] Add status watching when supported by the selected client API.
- [ ] Add mockable RPC tests for all status and failure cases.
- [ ] Acceptance: RPC readiness is independently observable and maps to the stable Python contract.

## Task 6 — Connect Python TorBridge to the sidecar

- [ ] Add `src/torbridge/tor/` backend interface and sidecar client.
- [ ] Preserve the existing external SOCKS mode as an explicit compatibility backend.
- [ ] Add managed-Arti start/status/stop methods to the service layer.
- [ ] Keep research cancellation separate from stopping Arti.
- [ ] Add MCP status fields and text-only responses before adding UI controls.
- [ ] Add Python tests with a fake sidecar executable.
- [ ] Acceptance: UI, MCP and audit events consume the same normalized status.

## Task 7 — Package and verify

- [ ] Pin official Arti source/release and verify release integrity.
- [ ] Build the Arti binary with the `rpc` feature for Windows, macOS and Linux.
- [ ] Package the matching sidecar and Arti binary per OS/architecture.
- [ ] Test private data directory creation, Unix socket permissions and Windows cookie-file ACLs.
- [ ] Run all Python and Rust CI matrices.
- [ ] Run fake-Arti end-to-end tests on all three OSes.
- [ ] Perform an opt-in real-Arti smoke test only on an authorized network.
- [ ] Request code review and fix all critical/important findings before opening a release PR.

## Required test matrix

| Layer | Linux | macOS | Windows |
|---|---:|---:|---:|
| Python unit/integration suite | required | required | required |
| Rust fmt/clippy/test | required | required | required |
| Fake Arti process lifecycle | required | required | required |
| Sidecar JSONL protocol | required | required | required |
| RPC transport/config contract | Unix socket | Unix socket | loopback + cookie |
| Real Tor bootstrap | opt-in only | opt-in only | opt-in only |

## Execution ledger

| Task | Status | Evidence |
|---|---|---|
| 1. Arti contract | pending | Official docs and Arti 2.9.0 mirror inspected; exact release pin still to be selected |
| 2. Rust workspace/CI | pending | No Rust files added yet |
| 3. Sidecar protocol | pending | Not implemented |
| 4. Process supervision | pending | Not implemented |
| 5. RPC adapter | pending | Not implemented |
| 6. Python integration | pending | Not implemented |
| 7. Packaging/verification | pending | Not implemented |
