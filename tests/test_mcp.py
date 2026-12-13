import asyncio
import unittest
from torbridge.mcp import MCPServer

class MCPTests(unittest.IsolatedAsyncioTestCase):
    def test_refuses_non_loopback_proxy(self):
        with self.assertRaises(ValueError):
            MCPServer(proxy_host="0.0.0.0")
    async def test_rejects_zero_proxy_port(self):
        with self.assertRaises(ValueError):
            MCPServer(proxy_port=0)

    async def test_initialize(self):
        result = await MCPServer().handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(result["result"]["serverInfo"]["name"], "torbridge-local")
        self.assertIn("tools", result["result"]["capabilities"])
    async def test_tools_list(self):
        result = await MCPServer().handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual({x["name"] for x in result["result"]["tools"]}, {"tor_connection_status", "tor_fetch_page"})
    async def test_rejects_non_allowlisted_host(self):
        result = await MCPServer().handle_message({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "tor_fetch_page", "arguments": {"url": "https://example.com/"}},
        })
        self.assertTrue(result["result"]["isError"])
        self.assertIn("allowlist", result["result"]["content"][0]["text"])
    async def test_unknown_method(self):
        result = await MCPServer().handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/run"})
        self.assertEqual(result["error"]["code"], -32601)
    async def test_connection_status_handshake(self):
        async def handler(reader, writer):
            await reader.readexactly(3)
            writer.write(b"\x05\x00")
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        listener = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = listener.sockets[0].getsockname()[1]
        try:
            status = await MCPServer(proxy_port=port).connection_status()
            self.assertIn('"socks5_proxy_reachable": true', status)
        finally:
            listener.close()
            await listener.wait_closed()
