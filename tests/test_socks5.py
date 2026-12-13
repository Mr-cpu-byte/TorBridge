import asyncio
import unittest
from torbridge.socks5 import socks5_http_get

class Socks5Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.server = await asyncio.start_server(self.handle_proxy, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
    async def handle_proxy(self, reader, writer):
        try:
            _, methods = await reader.readexactly(2)
            await reader.readexactly(methods)
            writer.write(b"\x05\x00")
            await writer.drain()
            head = await reader.readexactly(4)
            if head[3] == 3:
                length = (await reader.readexactly(1))[0]
                host = (await reader.readexactly(length)).decode()
            else:
                raise AssertionError("expected SOCKS5 domain-name mode")
            port = int.from_bytes(await reader.readexactly(2), "big")
            self.requests.append((host, port))
            writer.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            request = await reader.readuntil(b"\r\n\r\n")
            self.requests.append(request.decode("latin-1"))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: 5\r\nConnection: close\r\n\r\nHello")
            await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()
    async def test_rejects_non_loopback_proxy_host(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            await socks5_http_get("http://docs.python.org/", proxy_host="example.com")

    async def test_rejects_invalid_proxy_port_and_limits(self):
        for kwargs in ({"proxy_port": 0}, {"max_bytes": 0}, {"timeout": 0},
                       {"timeout": float("nan")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                await socks5_http_get("http://docs.python.org/", **kwargs)

    async def test_fetches_via_socks5_domain_mode(self):
        response = await socks5_http_get("http://docs.python.org/hello", proxy_host="127.0.0.1",
                                         proxy_port=self.port, timeout=2, max_bytes=1024)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, "Hello")
        self.assertEqual(self.requests[0], ("docs.python.org", 80))
        self.assertIn("GET /hello HTTP/1.1", self.requests[1])
