import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_input_reaches_research_engine_and_returns_run_status(self):
        async def reject_socks_handshake(reader, writer):
            try:
                await reader.read(3)
            finally:
                writer.close()
                await writer.wait_closed()

        proxy_server = await asyncio.start_server(
            reject_socks_handshake,
            host="127.0.0.1",
            port=0,
        )
        proxy_port = proxy_server.sockets[0].getsockname()[1]
        try:
            with tempfile.TemporaryDirectory() as data_dir:
                server = StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "torbridge.mcp"],
                    env={
                        "PYTHONPATH": str(ROOT / "src"),
                        "TORBRIDGE_DATA_DIR": data_dir,
                        "TORBRIDGE_SOCKS_PORT": str(proxy_port),
                    },
                )
                async with Client(server) as client:
                    started = await client.call_tool(
                        "research_start",
                        {"urls": ["https://docs.python.org/"]},
                    )
                    self.assertFalse(started.is_error, started.content)
                    run = json.loads(started.content[0].text)
                    self.assertIn(run["status"], {"running", "completed", "partial", "failed"})
                    self.assertEqual(run["source_count"], 1)

                    payload = None
                    for _ in range(100):
                        status = await client.call_tool(
                            "research_run_status",
                            {"run_id": run["run_id"]},
                        )
                        self.assertFalse(status.is_error, status.content)
                        payload = json.loads(status.content[0].text)
                        if payload["run"]["status"] in {"completed", "partial", "failed"}:
                            break
                        await asyncio.sleep(0.02)

                    self.assertIsNotNone(payload)
                    self.assertEqual(payload["run"]["run_id"], run["run_id"])
                    # The local test proxy deliberately rejects SOCKS5 authentication,
                    # proving the research result travels back without public networking.
                    self.assertEqual(payload["run"]["status"], "failed")

                    result = await client.call_tool(
                        "research_run_result",
                        {"run_id": run["run_id"]},
                    )
                    self.assertFalse(result.is_error, result.content)
                    result_payload = json.loads(result.content[0].text)
                    self.assertTrue(result_payload["available"])
                    self.assertEqual(result_payload["sources"][0]["status"], "failed")
        finally:
            proxy_server.close()
            await proxy_server.wait_closed()

    async def test_process_starts_and_exposes_research_tools_through_official_client(self):
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "torbridge.mcp"],
            env={"PYTHONPATH": str(ROOT / "src")},
        )
        async with Client(server) as client:
            tools = await client.list_tools()
            tool_names = {tool.name for tool in tools.tools}
            self.assertEqual(client.server_info.name, "torbridge-local")
            expected_tools = {
                "tor_connection_status",
                "tor_fetch_page",
                "research_start",
                "research_run_status",
                "research_run_result",
                "research_run_control_text",
                "arti_status",
            }
            self.assertTrue(expected_tools.issubset(tool_names))
            self.assertLessEqual(tool_names, expected_tools | {"research_run_control"})
            self.assertFalse({"arti_start", "arti_stop"} & tool_names)


if __name__ == "__main__":
    unittest.main()
