# Managed Arti bundle

TorBridge's Rust sidecar starts only a locally packaged Arti executable. It does
not download or update Tor at runtime.

## Build the bundle

1. Use an existing Arti source checkout at a commit you have reviewed and pinned.
2. Build the binary and generate its integrity manifest:

```bash
python scripts/build-arti-bundle.py \
  --source /path/to/arti-checkout \
  --output /path/to/torbridge-arti-bundle \
  --expected-commit FULL_AUDITED_GIT_SHA
```

The script verifies the exact source commit and a clean working tree, builds
package `arti` with `--features rpc` and `--locked`, copies the executable to
`bin/`, and writes `arti-manifest.json` with the version, required feature and
SHA-256 digest. The Rust sidecar refuses to launch a binary whose digest does not
match.

Build the TorBridge sidecar separately from this repository:

```bash
cargo build --release -p torbridge-arti
```

## Configure the local application

Set these environment variables for the TorBridge MCP process:

- `TORBRIDGE_ARTI_SIDECAR`: absolute path to the `torbridge-arti` executable.
- `TORBRIDGE_ARTI_BUNDLE`: directory containing `arti-manifest.json` and `bin/arti` (or `arti.exe`).
- `TORBRIDGE_ARTI_DATA_DIR`: optional private data directory; TorBridge chooses an OS-specific user data directory if omitted.
- `TORBRIDGE_SOCKS_PORT`: optional override; the managed Arti default is loopback port 9150.

The managed config binds SOCKS5 and RPC to loopback only. The model-facing MCP tool `arti_status` is read-only and reports process, RPC and
bootstrap states separately. Starting and stopping Arti are reserved for a trusted
local operator interface; they are not exposed as model tools. A second TorBridge
sidecar can attach to an already-running managed Arti instance for status, but it
will not stop a process it does not own.

The integrity manifest must be protected by the signed application package in a
production release. A hash manifest alone is not a signature.

Use TorBridge only on networks where Tor use is permitted. It is not designed
to bypass school, workplace or other network rules. Research remains limited to
allowlisted public technical documentation; onion services and arbitrary
destinations are not supported.
