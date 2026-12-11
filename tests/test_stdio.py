import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

class StdioTests(unittest.TestCase):
    def test_process_handles_initialize_and_tools_list(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        result = subprocess.run([sys.executable, "-m", "torbridge.mcp"],
                                input="\n".join(json.dumps(x) for x in requests) + "\n",
                                text=True, capture_output=True, cwd=ROOT, env=env, timeout=5, check=True)
        output = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(output), 2)
        self.assertEqual(output[0]["result"]["serverInfo"]["name"], "torbridge-local")
        self.assertEqual(len(output[1]["result"]["tools"]), 2)
        self.assertEqual(result.stderr, "")
