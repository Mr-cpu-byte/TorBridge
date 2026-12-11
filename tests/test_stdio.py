import asyncio
import sys
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


class StdioTests(unittest.IsolatedAsyncioTestCase):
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
            self.assertTrue(
                {
                    "tor_connection_status",
                    "tor_fetch_page",
                    "research_start",
                    "research_run_status",
                    "research_run_result",
                }.issubset(tool_names)
            )


if __name__ == "__main__":
    unittest.main()
