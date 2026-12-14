"""Cross-platform tests for the Python-to-Rust Arti sidecar JSONL bridge."""
from __future__ import annotations

import sys
import unittest

from torbridge.arti_sidecar import ArtiSidecarClient, ArtiSidecarError


FAKE_SIDECAR = r"""
import json
import sys

for line in sys.stdin:
    request = json.loads(line)
    operation = request["operation"]
    if operation == "status":
        result = {
            "process": "running",
            "rpc": "ready",
            "bootstrap": "bootstrapping",
            "socks": "listening",
            "bootstrap_percent": 73,
            "blocked_reason": None,
            "error": None,
        }
    elif operation == "start":
        result = {
            "process": "running",
            "rpc": "ready",
            "bootstrap": "bootstrapping",
            "socks": "listening",
            "bootstrap_percent": 12,
            "blocked_reason": None,
            "error": None,
        }
    elif operation == "stop" or operation == "shutdown":
        result = {
            "process": "stopped",
            "rpc": "unavailable",
            "bootstrap": "unknown",
            "socks": "unavailable",
            "bootstrap_percent": None,
            "blocked_reason": None,
            "error": None,
        }
    else:
        result = {"error": "unsupported"}
    response_id = "wrong-id" if operation == "bad-id-test" else request["request_id"]
    print(json.dumps({
        "protocol_version": 1,
        "request_id": response_id,
        "ok": True,
        "result": result,
    }), flush=True)
    if operation == "shutdown":
        break
"""


class ArtiSidecarBridgeTests(unittest.TestCase):
    def make_client(self) -> ArtiSidecarClient:
        return ArtiSidecarClient(
            sys.executable,
            command=[sys.executable, "-u", "-c", FAKE_SIDECAR],
        )

    def test_status_and_lifecycle_snapshots_reach_python_unchanged(self) -> None:
        client = self.make_client()
        try:
            status = client.status()
            self.assertEqual(status["process"], "running")
            self.assertEqual(status["rpc"], "ready")
            self.assertEqual(status["bootstrap"], "bootstrapping")
            self.assertEqual(status["bootstrap_percent"], 73)

            started = client.start()
            self.assertEqual(started["bootstrap_percent"], 12)

            stopped = client.stop()
            self.assertEqual(stopped["process"], "stopped")
        finally:
            client.close()

    def test_request_id_mismatch_is_rejected(self) -> None:
        client = self.make_client()
        try:
            with self.assertRaises(ArtiSidecarError):
                client.request("bad-id-test")
        finally:
            client.close()

    def test_unsupported_protocol_version_is_rejected(self) -> None:
        incompatible = FAKE_SIDECAR.replace('"protocol_version": 1', '"protocol_version": 2')
        client = ArtiSidecarClient(
            sys.executable,
            command=[sys.executable, "-u", "-c", incompatible],
        )
        try:
            with self.assertRaisesRegex(ArtiSidecarError, "protocol version"):
                client.status()
        finally:
            client.close()

    def test_non_object_response_is_rejected(self) -> None:
        client = ArtiSidecarClient(
            sys.executable,
            command=[sys.executable, "-u", "-c", "print('[]', flush=True)"],
        )
        try:
            with self.assertRaisesRegex(ArtiSidecarError, "JSON object"):
                client.status()
        finally:
            client.close()

    def test_missing_sidecar_response_times_out_and_terminates_process(self) -> None:
        client = ArtiSidecarClient(
            sys.executable,
            command=[
                sys.executable,
                "-u",
                "-c",
                "import sys, time; sys.stdin.readline(); time.sleep(10)",
            ],
            response_timeout=0.1,
        )
        try:
            with self.assertRaisesRegex(ArtiSidecarError, "timed out"):
                client.status()
            self.assertIsNone(client._process)
        finally:
            client.close()

    def test_non_positive_response_timeout_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "must be positive"):
            ArtiSidecarClient(sys.executable, response_timeout=0)

    def test_unknown_operation_is_rejected_before_starting_process(self) -> None:
        client = self.make_client()
        try:
            with self.assertRaises(ValueError):
                client.request("execute_arbitrary_command")
            self.assertIsNone(client._process)
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()
