"""Read-only HTTP client that resolves destinations through a SOCKS5 proxy."""
from __future__ import annotations
import asyncio
import ipaddress
import math
import ssl
from dataclasses import dataclass
from urllib.parse import quote
from .safety import validate_target_url

@dataclass(frozen=True)
class FetchResponse:
    status: int
    content_type: str
    body: str

async def socks5_http_get(url: str, *, proxy_host: str = "127.0.0.1",
                          proxy_port: int = 9050, timeout: float = 15.0,
                          max_bytes: int = 512_000) -> FetchResponse:
    if not isinstance(proxy_host, str):
        raise ValueError("SOCKS5 proxy host must be a loopback IP address")
    if proxy_host == "localhost":
        proxy_host = "127.0.0.1"
    try:
        if not ipaddress.ip_address(proxy_host).is_loopback:
            raise ValueError("TorBridge only connects to a loopback SOCKS5 proxy")
    except ValueError as exc:
        raise ValueError("SOCKS5 proxy host must be 127.0.0.1 or ::1") from exc
    if not isinstance(proxy_port, int) or isinstance(proxy_port, bool) or not 1 <= proxy_port <= 65535:
        raise ValueError("SOCKS5 port must be between 1 and 65535")
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 1:
        raise ValueError("max_bytes must be a positive integer")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite number")
    parsed = validate_target_url(url)
    host = parsed.hostname
    assert host is not None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        path += "?" + quote(parsed.query, safe="/%:@!$&'()*+,;=?-._~")
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_connection(proxy_host, proxy_port)
        try:
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            if await reader.readexactly(2) != b"\x05\x00":
                raise ConnectionError("SOCKS5 proxy does not support unauthenticated local connections")
            host_bytes = host.encode("idna")
            if len(host_bytes) > 255:
                raise ValueError("Hostname is too long")
            writer.write(b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes + port.to_bytes(2, "big"))
            await writer.drain()
            reply = await reader.readexactly(4)
            if reply[0] != 5 or reply[1] != 0:
                raise ConnectionError(f"SOCKS5 CONNECT failed with reply code {reply[1]}")
            if reply[3] == 1:
                await reader.readexactly(4)
            elif reply[3] == 3:
                await reader.readexactly((await reader.readexactly(1))[0])
            elif reply[3] == 4:
                await reader.readexactly(16)
            else:
                raise ConnectionError("SOCKS5 proxy returned an invalid address type")
            await reader.readexactly(2)
            if parsed.scheme == "https":
                await writer.start_tls(ssl.create_default_context(), server_hostname=host)
            request = (f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                       "User-Agent: TorBridge/0.1 (+read-only documentation fetcher)\r\n"
                       "Accept: text/html, text/plain, application/json;q=0.8\r\n"
                       "Accept-Encoding: identity\r\nConnection: close\r\n\r\n")
            writer.write(request.encode("ascii"))
            await writer.drain()
            raw_headers = await reader.readuntil(b"\r\n\r\n")
            if len(raw_headers) > 32_768:
                raise ValueError("Response headers exceed the 32 KiB limit")
            lines = raw_headers.decode("latin-1").split("\r\n")
            status_parts = lines[0].split(" ", 2)
            if len(status_parts) < 2 or not status_parts[1].isdigit():
                raise ValueError("Invalid HTTP status line")
            status = int(status_parts[1])
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            if 300 <= status < 400:
                raise ValueError("Redirects are disabled in the first release")
            content_type = headers.get("content-type", "application/octet-stream").lower()
            if not any(x in content_type for x in ("text/html", "text/plain", "application/json", "application/xml")):
                raise ValueError("Only text-based documentation responses are supported")
            if "chunked" in headers.get("transfer-encoding", "").lower():
                body_bytes = await _read_chunked(reader, max_bytes)
            elif "content-length" in headers:
                size = int(headers["content-length"])
                if size > max_bytes:
                    raise ValueError("Response body exceeds the configured size limit")
                body_bytes = await reader.readexactly(size)
            else:
                collected = bytearray()
                while True:
                    part = await reader.read(min(65_536, max_bytes + 1 - len(collected)))
                    if not part:
                        break
                    collected.extend(part)
                    if len(collected) > max_bytes:
                        raise ValueError("Response body exceeds the configured size limit")
                body_bytes = bytes(collected)
            charset = "utf-8"
            for part in content_type.split(";")[1:]:
                if part.strip().startswith("charset="):
                    charset = part.split("=", 1)[1].strip(' "')
            try:
                body = body_bytes.decode(charset, errors="replace")
            except LookupError:
                body = body_bytes.decode("utf-8", errors="replace")
            return FetchResponse(status, content_type, body)
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, ssl.SSLError):
                pass

async def _read_chunked(reader: asyncio.StreamReader, max_bytes: int) -> bytes:
    chunks = bytearray()
    while True:
        line = await reader.readline()
        if not line:
            raise ConnectionError("Unexpected end of chunked response")
        size = int(line.split(b";", 1)[0].strip(), 16)
        if size == 0:
            while await reader.readline() not in (b"\r\n", b""):
                pass
            break
        if len(chunks) + size > max_bytes:
            raise ValueError("Response body exceeds the configured size limit")
        chunks.extend(await reader.readexactly(size))
        await reader.readexactly(2)
    return bytes(chunks)
