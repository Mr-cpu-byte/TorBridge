"""TorBridge command-line entry points."""
from __future__ import annotations
import argparse
import asyncio
from .mcp import MCPServer, main as mcp_main

def main() -> None:
    parser = argparse.ArgumentParser(prog="torbridge", description="TorBridge local read-only MCP connector")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("mcp", help="Run the local MCP server over stdio")
    status = sub.add_parser("status", help="Check the local SOCKS5 proxy")
    status.add_argument("--host", default="127.0.0.1")
    status.add_argument("--port", type=int, default=9050)
    args = parser.parse_args()
    if args.command == "mcp":
        mcp_main()
    elif args.command == "status":
        print(asyncio.run(MCPServer(args.host, args.port).connection_status()))

if __name__ == "__main__":
    main()
