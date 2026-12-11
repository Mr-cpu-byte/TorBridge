"""Conservative URL policy for the first TorBridge release."""
from __future__ import annotations
import ipaddress
import re
from html.parser import HTMLParser
from urllib.parse import SplitResult, urlsplit

ALLOWED_HOSTS = frozenset({
    "docs.python.org", "docs.rs", "github.com", "gitlab.com",
    "arti.torproject.org", "torproject.org", "www.torproject.org",
    "developers.openai.com", "platform.claude.com", "ai.google.dev",
    "developer.mozilla.org", "modelcontextprotocol.io", "tauri.app", "v2.tauri.app",
})

def validate_target_url(url: str) -> SplitResult:
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("URL must be a string of at most 2048 characters")
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only HTTP(S) URLs with a hostname are supported")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URLs containing credentials are not allowed")
    host = parsed.hostname.rstrip(".").lower()
    if host.endswith(".onion"):
        raise ValueError("Onion addresses are not enabled in this documentation-focused release")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".test", ".invalid")):
        raise ValueError("Local and internal hostnames are not allowed")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP-literal destinations are not allowed")
    if not any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_HOSTS):
        raise ValueError("This host is not in TorBridge's first-release documentation allowlist")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid URL port") from exc
    if port not in (None, 443 if parsed.scheme == "https" else 80):
        raise ValueError("Only standard HTTP and HTTPS ports are allowed")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
        raise ValueError("Invalid hostname")
    return parsed

class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.hidden_depth += 1
        elif tag.lower() in {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "section", "article"}:
            self.parts.append("\n")
    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag.lower() in {"p", "div", "li", "h1", "h2", "h3", "h4", "section", "article"}:
            self.parts.append("\n")
    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            text = " ".join(data.split())
            if text:
                self.parts.append(text)

def extract_readable_text(document: str, limit: int = 20_000) -> str:
    parser = _TextExtractor()
    parser.feed(document)
    return " ".join(" ".join(parser.parts).split())[:limit]
