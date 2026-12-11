import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StdioTests(unittest.TestCase):
    def test_process_handles_initialize_and_lists_all_research_tools(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        result = subprocess.run(
            [sys.executable, "-m", "torbridge.mcp"],
            input="\n".join(json.dumps(item) for item in requests) + "\n",
            text=True,
            capture_output=True,
            cwd=ROOT,
            env=env,
            timeout=10,
            check=True,
        )
        messages = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        responses = {message.get("id"): message for message in messages if "id" in message}
        self.assertIn(1, responses)
        self.assertIn(2, responses)
        self.assertEqual(responses[1]["result"]["serverInfo"]["name"], "torbridge-local")
        tool_names = {tool["name"] for tool in responses[2]["result"]["tools"]}
        self.assertTrue(
            {
                "tor_connection_status",
                "tor_fetch_page",
                "research_start",
                "research_run_status",
                "research_run_result",
            }.issubset(tool_names)
        )
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
