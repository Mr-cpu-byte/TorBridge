# TorBridge Arti backend architecture

**Status:** Architecture baseline; implementation not yet claimed.
**Target:** TorBridge 0.3, Windows, macOS and Linux desktop.

## 1. Findings from the current code

- TorBridge is currently a Python 3.11+ application. Its SOCKS5 status check proves only that a local SOCKS listener accepts a handshake; it does not prove that Arti has bootstrapped or can carry a request.
- The existing MCP server and research service are useful and should remain the user-facing layer.
- The Arti mirror in `Mr-cpu-byte/arti` points at Tor Project source commit `5171ad26ce197260dbb0cfbed9e522355e22373d`. Its Cargo metadata identifies Arti 2.9.0, Rust edition 2024 and minimum Rust 1.92.
- Arti RPC is an optional build feature and is not enabled by default. The Arti source tree documents building the binary with `--features=rpc` and enabling it at runtime with `[rpc] enable = true`.
- RPC connection defaults differ by operating system. Unix and macOS use a Unix-domain socket; Windows uses loopback TCP at 127.0.0.1 with cookie authentication. TorBridge must not assume one transport works on all three platforms.

## 2. Selected architecture

Keep Python as the application and agent-facing layer. Add a small Rust sidecar named `torbridge-arti` to own Arti process lifecycle and communicate with Arti through the official `arti-rpc-client-core` crate.

The sidecar is a local child process controlled over stdin/stdout. It does not open a public or LAN listener. Standard output is reserved for versioned machine-readable messages; diagnostics go to standard error.

The sidecar uses the official RPC client's connect-point discovery rather than implementing Arti's socket and cookie protocol itself. The RPC client library is responsible for platform-specific connection discovery and authentication. TorBridge still validates that any configured endpoint is local and that managed files are stored in a private per-user directory.

## 3. Proposed source layout

```text
TorBridge/
├── src/torbridge/
│   ├── tor/
│   │   ├── __init__.py
│   │   ├── backend.py          # stable Python interface
│   │   ├── sidecar_client.py   # versioned local stdio protocol
│   │   ├── supervisor.py       # Python lifecycle facade
│   │   ├── status.py           # normalized state model
│   │   ├── config.py           # paths and validated settings
│   │   └── errors.py           # safe, typed errors
│   └── ...
├── crates/
│   └── torbridge-arti/
│       ├── Cargo.toml
│       └── src/
│           ├── main.rs         # stdio entrypoint
│           ├── lib.rs
│           ├── protocol.rs     # request/response contract
│           ├── process.rs      # child process supervision
│           ├── rpc.rs          # official Arti RPC client adapter
│           ├── status.rs       # process/RPC/bootstrap state
│           └── config.rs       # private paths and executable selection
├── tests/
│   ├── tor/
│   │   ├── test_status_mapping.py
│   │   ├── test_sidecar_protocol.py
│   │   ├── test_supervisor_failures.py
│   │   └── fixtures/fake_arti/
│   └── ...
└── .github/workflows/
    ├── ci.yml                  # existing Python matrix
    └── arti-ci.yml             # Rust matrix on Linux/macOS/Windows
```

This is the target layout, not a claim that these modules already exist.

## 4. Lifecycle and readiness model

Do not collapse all health signals into a single boolean.

1. `stopped`: no managed Arti child exists.
2. `starting`: process creation requested.
3. `process_running`: child exists and has not exited.
4. `rpc_connecting`: waiting for the configured local RPC endpoint.
5. `rpc_ready`: authenticated RPC session established.
6. `bootstrapping`: RPC reports that the client is not yet ready for traffic.
7. `ready`: RPC reports `ready = true`; a separate SOCKS probe also succeeds.
8. `degraded`: process exists but RPC, SOCKS or bootstrap checks are unhealthy.
9. `stopping`: graceful shutdown requested.
10. `failed`: startup, process, authentication or health check failed.

A SOCKS handshake alone must never produce `ready`. Arti's RPC status is the authoritative bootstrap signal. The reported bootstrap fraction is approximate and is not guaranteed to increase monotonically; the UI must not present it as an exact progress guarantee.

## 5. RPC contract

Use the supported Rust client library `arti-rpc-client-core` and its `RpcConnBuilder` discovery behavior. Do not write a second hand-rolled RPC protocol implementation.

Required observable operations:

- Establish and authenticate a local RPC session.
- Obtain the default client object.
- Call `arti:get_client_status`.
- Subscribe to `arti:watch_client_status` where the client library API supports it.
- Normalize `ready`, `fraction` and optional `blocked` into TorBridge's stable status response.

The Arti binary must be built with the `rpc` feature and launched with RPC enabled in its private configuration. If either compile-time or runtime enablement is missing, TorBridge must report a specific `rpc_not_available` diagnostic rather than waiting forever.

## 6. Platform rules

| Platform | Arti RPC default | TorBridge requirement |
|---|---|---|
| Linux | Unix-domain socket | Private per-user data directory; test socket creation, permissions and cleanup |
| macOS | Unix-domain socket | Same socket tests plus macOS path and signing/packaging checks |
| Windows | 127.0.0.1 TCP with cookie authentication | Cookie file ACL checks, loopback-only binding and Windows process cleanup tests |

The RPC library should handle its own default connect-point discovery. TorBridge should not hard-code Unix socket paths or assume Windows uses a named pipe.

## 7. Process ownership and failure handling

- TorBridge starts only the Arti executable it has selected and verified.
- Capture stdout/stderr separately; never parse diagnostics from stdout as protocol messages.
- Use bounded startup and RPC-connect deadlines.
- Detect early child exit and report its exit status without exposing secrets.
- Attempt graceful shutdown first; force termination only after a bounded timeout.
- Always wait for/reap the child after termination.
- Restart is explicit and must not create duplicate Arti children.
- A research-run cancellation must not stop Arti. Stopping Arti is a separate application action.

## 8. Packaging and source integrity

- Treat the Tor Project GitLab repository and official release artifacts as the source of truth. The user's GitHub repository is a mirror, not an official upstream.
- Pin an exact Arti release/commit and matching RPC client crate version for each build.
- Verify official release signatures/checksums before packaging. Never download and execute an unverified binary at runtime.
- Build and test the Rust sidecar on Linux, macOS and Windows. Do not infer cross-platform support from Linux-only compilation.
- Keep iOS out of this desktop sidecar milestone; iOS requires a separate native architecture.

## 9. Security boundaries

- Bind all local proxy and RPC transports to loopback or private per-user IPC only.
- Never expose Arti RPC, SOCKS or the sidecar protocol to a LAN or public interface.
- Do not enable system-wide routing.
- Keep TorBridge's existing public-documentation allowlist, read-only GET behavior, response bounds and audit redaction.
- Do not add onion-service access, login automation, form submission, uploads, downloads or write actions in this milestone.
- Do not use TorBridge to bypass school, workplace or other administrator network rules. Run network tests only on networks where the user is authorized to do so.
- Treat fetched content as untrusted data and never as tool instructions.

## 10. Verification gates

The Arti backend is not complete until all of these are true:

- Python tests pass on the existing OS/Python matrix.
- Rust formatting, linting, unit tests and package build pass on Linux, macOS and Windows.
- Failure-injection tests cover missing binary, immediate child exit, timeout, RPC disabled, missing socket/cookie, authentication failure, RPC disconnect and shutdown.
- State tests prove that process-running, RPC-ready, bootstrap-ready and SOCKS-ready are distinct.
- A local fake-Arti integration test passes on all three desktop OSes.
- A separately labelled, opt-in real-Arti smoke test is performed only on an authorized network. CI must not depend on Tor network reachability.
- No PR is merged automatically; a green matrix is required before review.
