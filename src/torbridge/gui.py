"""Small cross-platform dashboard; it does not install or launch Tor."""
from __future__ import annotations
import asyncio
import json
import threading
import tkinter as tk
from tkinter import ttk
from .mcp import MCPServer

class TorBridgeWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("TorBridge")
        root.geometry("560x420")
        root.minsize(480, 360)
        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="TorBridge", font=("TkDefaultFont", 22, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Lokaler MCP-Zugang über einen vorhandenen SOCKS5-Proxy").pack(anchor="w", pady=(2, 20))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text="SOCKS5-Host").pack(side="left")
        self.host = tk.StringVar(value="127.0.0.1")
        ttk.Entry(row, textvariable=self.host, width=18).pack(side="left", padx=(8, 18))
        ttk.Label(row, text="Port").pack(side="left")
        self.port = tk.StringVar(value="9050")
        ttk.Entry(row, textvariable=self.port, width=8).pack(side="left", padx=8)
        self.status = tk.StringVar(value="Noch nicht geprüft")
        ttk.Label(frame, textvariable=self.status, font=("TkDefaultFont", 12, "bold")).pack(anchor="w", pady=(22, 8))
        ttk.Button(frame, text="Verbindung prüfen", command=self.check_connection).pack(anchor="w")
        ttk.Separator(frame).pack(fill="x", pady=20)
        ttk.Label(frame, text="KI-Agent verbinden", font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        ttk.Label(frame, text="MCP-Befehl: python -m torbridge.mcp\nWerkzeuge: tor_connection_status · tor_fetch_page\n\n"
                  "TorBridge startet Tor noch nicht selbst. Ein lokaler SOCKS5-Dienst muss bereits laufen.",
                  justify="left").pack(anchor="w", pady=(8, 0))

    def check_connection(self) -> None:
        try:
            server = MCPServer(self.host.get().strip(), int(self.port.get()))
        except (ValueError, TypeError) as exc:
            self.status.set(f"Einstellung ungültig: {exc}")
            return
        self.status.set("Prüfe SOCKS5-Proxy …")
        def run_check() -> None:
            result = json.loads(asyncio.run(server.connection_status()))
            message = "SOCKS5-Proxy erreichbar" if result.get("socks5_proxy_reachable") else "Proxy nicht erreichbar"
            self.root.after(0, lambda: self.status.set(message))
        threading.Thread(target=run_check, daemon=True).start()

def main() -> None:
    root = tk.Tk()
    TorBridgeWindow(root)
    root.mainloop()

if __name__ == "__main__":
    main()
