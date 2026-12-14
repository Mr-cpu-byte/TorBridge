"""Cross-platform desktop dashboard for TorBridge connection and research activity."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .events import ResearchEventStore
from .mcp import MCPServer


class TorBridgeWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("TorBridge")
        root.geometry("900x650")
        root.minsize(720, 520)
        self._configure_theme()

        self.store = ResearchEventStore(self._database_path())
        self._pending_controls: set[str] = set()

        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="TorBridge", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            frame,
            text="Lokale Recherche-Schnittstelle für KI-Agenten",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(2, 14))

        notebook = ttk.Notebook(frame)
        notebook.pack(fill="both", expand=True)

        connection_tab = ttk.Frame(notebook, padding=16)
        activity_tab = ttk.Frame(notebook, padding=16)
        notebook.add(connection_tab, text="Verbindung")
        notebook.add(activity_tab, text="Aktivität")

        self._build_connection_tab(connection_tab)
        self._build_activity_tab(activity_tab)
        self._refresh_activity_loop()

    @staticmethod
    def _database_path() -> Path:
        configured = os.environ.get("TORBRIDGE_DATA_DIR")
        storage_dir = Path(configured).expanduser() if configured else Path.home() / ".torbridge"
        return storage_dir / "research.sqlite3"

    def _configure_theme(self) -> None:
        self.root.configure(background="#10191c")
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background="#10191c", foreground="#e8f4f2")
        style.configure("TFrame", background="#10191c")
        style.configure("TLabel", background="#10191c", foreground="#e8f4f2")
        style.configure("Title.TLabel", font=("TkDefaultFont", 22, "bold"), foreground="#5eead4")
        style.configure("Subtitle.TLabel", foreground="#c4b5fd")
        style.configure("TNotebook", background="#10191c", borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background="#29213a",
            foreground="#f5f3ff",
            padding=(14, 8),
        )
        style.map("TNotebook.Tab", background=[("selected", "#0f766e")])
        style.configure(
            "Treeview",
            background="#172528",
            fieldbackground="#172528",
            foreground="#e8f4f2",
            rowheight=26,
        )
        style.map("Treeview", background=[("selected", "#155e63")])
        style.configure("TButton", background="#1c3437", foreground="#e8f4f2", padding=(10, 6))
        style.map("TButton", background=[("active", "#0f766e")])

    def _build_connection_tab(self, frame: ttk.Frame) -> None:
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text="SOCKS5-Host").pack(side="left")
        self.host = tk.StringVar(value="127.0.0.1")
        ttk.Entry(row, textvariable=self.host, width=18).pack(side="left", padx=(8, 18))
        ttk.Label(row, text="Port").pack(side="left")
        default_port = "9150" if os.getenv("TORBRIDGE_ARTI_SIDECAR") else "9050"
        self.port = tk.StringVar(value=os.getenv("TORBRIDGE_SOCKS_PORT", default_port))
        ttk.Entry(row, textvariable=self.port, width=8).pack(side="left", padx=8)

        self.status = tk.StringVar(value="Noch nicht geprüft")
        ttk.Label(
            frame,
            textvariable=self.status,
            font=("TkDefaultFont", 12, "bold"),
        ).pack(anchor="w", pady=(22, 8))
        ttk.Button(frame, text="Verbindung prüfen", command=self.check_connection).pack(anchor="w")

        ttk.Separator(frame).pack(fill="x", pady=20)
        ttk.Label(frame, text="KI-Agent verbinden", font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        ttk.Label(
            frame,
            text=(
                "MCP-Befehl: python -m torbridge.mcp\n"
                "Agenten-Werkzeuge: tor_connection_status · tor_fetch_page · arti_status · research_start · research_run_status · research_run_result · research_run_control_text\n\n"
                "Mit einem lokal eingerichteten Arti-Paket kann TorBridge den Prozess verwalten. "
                "Ohne Paket nutzt es den konfigurierten lokalen SOCKS5-Dienst. "
                "TorBridge darf nur in Netzwerken verwendet werden, in denen die Nutzung erlaubt ist."
            ),
            justify="left",
            wraplength=760,
        ).pack(anchor="w", pady=(8, 0))

    def _build_activity_tab(self, frame: ttk.Frame) -> None:
        ttk.Label(
            frame,
            text="Forschungsverläufe",
            font=("TkDefaultFont", 13, "bold"),
        ).pack(anchor="w")

        columns = ("status", "updated", "client")
        self.run_tree = ttk.Treeview(frame, columns=columns, show="headings", height=8)
        self.run_tree.heading("status", text="Status")
        self.run_tree.heading("updated", text="Zuletzt aktualisiert")
        self.run_tree.heading("client", text="Agent")
        self.run_tree.column("status", width=110, stretch=False)
        self.run_tree.column("updated", width=230, stretch=False)
        self.run_tree.column("client", width=180)
        self.run_tree.pack(fill="x", pady=(8, 10))
        self.run_tree.bind("<<TreeviewSelect>>", self.show_selected_run_events)

        controls = ttk.Frame(frame)
        controls.pack(fill="x", pady=(0, 10))
        ttk.Button(
            controls, text="Pause", command=lambda: self.request_control("pause")
        ).pack(side="left")
        ttk.Button(
            controls, text="Fortsetzen", command=lambda: self.request_control("resume")
        ).pack(side="left", padx=8)
        ttk.Button(
            controls, text="Abbrechen", command=lambda: self.request_control("cancel")
        ).pack(side="left")
        ttk.Button(
            controls, text="Aktualisieren", command=self.refresh_activity
        ).pack(side="right")

        self.activity_status = tk.StringVar(value="Warte auf Forschungsaktivitäten")
        ttk.Label(frame, textvariable=self.activity_status, foreground="#5eead4").pack(
            anchor="w", pady=(0, 8)
        )
        ttk.Label(frame, text="Ereignisprotokoll", font=("TkDefaultFont", 11, "bold")).pack(
            anchor="w"
        )
        self.event_text = tk.Text(
            frame,
            height=12,
            wrap="word",
            state="disabled",
            background="#172528",
            foreground="#e8f4f2",
            insertbackground="#5eead4",
            relief="flat",
            padx=10,
            pady=8,
        )
        self.event_text.pack(fill="both", expand=True, pady=(6, 8))
        ttk.Label(
            frame,
            text=(
                "Steuerbefehle werden lokal über die gemeinsame Datenbank an den laufenden "
                "MCP-Prozess übergeben. Ohne aktiven MCP-Prozess bleiben sie ausstehend."
            ),
            style="Subtitle.TLabel",
            wraplength=760,
        ).pack(anchor="w")

    def check_connection(self) -> None:
        try:
            server = MCPServer(self.host.get().strip(), int(self.port.get()))
        except (ValueError, TypeError) as exc:
            self.status.set(f"Einstellung ungültig: {exc}")
            return

        self.status.set("Prüfe SOCKS5-Proxy …")

        def run_check() -> None:
            try:
                result = json.loads(asyncio.run(server.connection_status()))
                message = (
                    "SOCKS5-Proxy erreichbar"
                    if result.get("socks5_proxy_reachable")
                    else "Proxy nicht erreichbar"
                )
            except Exception as exc:
                message = f"Verbindungsprüfung fehlgeschlagen ({type(exc).__name__})"
            self.root.after(0, lambda: self.status.set(message))

        threading.Thread(target=run_check, daemon=True).start()

    def refresh_activity(self) -> None:
        try:
            runs = self.store.list_recent_runs(limit=50)
            run_ids = {run["run_id"] for run in runs}
            existing = set(self.run_tree.get_children())

            for run in runs:
                run_id = run["run_id"]
                values = (
                    run["status"],
                    run["updated_at"],
                    run.get("client_id") or "",
                )
                if run_id in existing:
                    self.run_tree.item(run_id, values=values)
                else:
                    self.run_tree.insert("", "end", iid=run_id, values=values)

            for stale_id in existing - run_ids:
                self.run_tree.delete(stale_id)

            self.activity_status.set(f"{len(runs)} Forschungsablauf/-abläufe gefunden")
            if self.run_tree.selection():
                self.show_selected_run_events()
        except Exception as exc:
            self.activity_status.set(f"Aktivitätsdaten nicht verfügbar ({type(exc).__name__})")
    def _refresh_activity_loop(self) -> None:
        self.refresh_activity()
        self.root.after(1500, self._refresh_activity_loop)

    def show_selected_run_events(self, _event: object | None = None) -> None:
        selection = self.run_tree.selection()
        if not selection:
            return
        run_id = selection[0]
        events = self.store.get_events(run_id, limit=100)
        lines: list[str] = []
        for event in events:
            status = f" · {event['status']}" if event.get("status") else ""
            lines.append(f"{event['timestamp']} · {event['event_type']}{status}")
            for key in ("url", "title", "preview", "error_code"):
                value = event.get(key)
                if value:
                    lines.append(f"  {key}: {value}")
            lines.append("")

        self.event_text.configure(state="normal")
        self.event_text.delete("1.0", "end")
        self.event_text.insert("1.0", "\n".join(lines) or "Noch keine Ereignisse.")
        self.event_text.configure(state="disabled")

    def request_control(self, action: str) -> None:
        selection = self.run_tree.selection()
        if not selection:
            self.activity_status.set("Bitte zuerst einen Forschungsablauf auswählen.")
            return

        try:
            request_id = self.store.queue_control_request(selection[0], action)
        except ValueError as exc:
            self.activity_status.set(str(exc))
            return

        self._pending_controls.add(request_id)
        self.activity_status.set(f"{action} angefordert; warte auf den MCP-Prozess …")
        self._poll_control_request(request_id, action)

    def _poll_control_request(
        self,
        request_id: str,
        action: str,
        *,
        attempts: int = 0,
    ) -> None:
        request = self.store.get_control_request(request_id)
        if request is None:
            self.activity_status.set("Steueranfrage nicht mehr vorhanden.")
            self._pending_controls.discard(request_id)
            return
        if request["status"] == "completed":
            self.activity_status.set(f"Steueraktion {action} abgeschlossen.")
            self._pending_controls.discard(request_id)
            self.refresh_activity()
            return
        if request["status"] == "failed":
            self.activity_status.set(
                f"Steueraktion fehlgeschlagen ({request.get('error_code') or 'unbekannt'})."
            )
            self._pending_controls.discard(request_id)
            return
        if attempts >= 100:
            self.activity_status.set(
                "Keine Rückmeldung vom MCP-Prozess. Die Steueranfrage kann weiterhin ausstehen."
            )
            self._pending_controls.discard(request_id)
            return
        self.root.after(
            300,
            lambda: self._poll_control_request(request_id, action, attempts=attempts + 1),
        )


def main() -> None:
    root = tk.Tk()
    TorBridgeWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
