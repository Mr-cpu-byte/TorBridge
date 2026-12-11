#!/usr/bin/env python3
"""Build a local RPC-enabled Arti bundle without downloading source at runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


def run(command: list[str], *, cwd: Path) -> str:
    completed = subprocess.run(
        command,
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Existing Arti source checkout")
    parser.add_argument("--output", type=Path, required=True, help="TorBridge Arti bundle directory")
    parser.add_argument(
        "--expected-commit",
        required=True,
        help="Full audited Git commit SHA expected in the source checkout",
    )
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", args.expected_commit):
        raise SystemExit("--expected-commit must be a full Git SHA")

    source = args.source.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if not (source / "Cargo.toml").is_file():
        raise SystemExit("--source must point to an Arti Cargo workspace")

    actual_commit = run(["git", "rev-parse", "HEAD"], cwd=source)
    if actual_commit.lower() != args.expected_commit.lower():
        raise SystemExit("Arti source commit does not match --expected-commit")
    if run(["git", "status", "--porcelain"], cwd=source):
        raise SystemExit("Arti source checkout must be clean before building")

    run(["cargo", "build", "--locked", "--release", "-p", "arti", "--features", "rpc"], cwd=source)

    binary_name = "arti.exe" if os.name == "nt" else "arti"
    built_binary = source / "target" / "release" / binary_name
    if not built_binary.is_file():
        raise SystemExit("Cargo build succeeded but the Arti executable was not found")

    destination = output / "bin" / binary_name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built_binary, destination)

    version = run([str(destination), "--version"], cwd=output)
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    manifest = {
        "version": version,
        "features": ["rpc"],
        "sha256": digest,
    }
    (output / "arti-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Created verified Arti bundle at {output}")


if __name__ == "__main__":
    main()
