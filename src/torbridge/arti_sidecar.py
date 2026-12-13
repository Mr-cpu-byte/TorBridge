"""Local JSONL client for the managed Arti Rust sidecar."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any, Sequence


class ArtiSidecarError(RuntimeError):
    """Raised when the local Arti sidecar cannot complete a request."""


class ArtiSidecarClient:
    _OPERATIONS = frozenset({"version", "status", "start", "stop", "shutdown"})

    def __init__(
        self,
        executable: str | Path,
        *,
        env: dict[str, str] | None = None,
        command: Sequence[str] | None = None,
    ) -> None:
        self.executable = Path(executable).expanduser().resolve()
        if not self.executable.is_file():
            raise ValueError("Configured Arti sidecar executable is missing")
        self.command = (
            [str(part) for part in command]
            if command is not None
            else [str(self.executable)]
        )
        if not self.command:
            raise ValueError("Arti sidecar command cannot be empty")
        self.env = os.environ.copy()
        if env:
            self.env.update(env)
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_environment(cls) -> ArtiSidecarClient | None:
        executable = os.getenv("TORBRIDGE_ARTI_SIDECAR")
        return cls(executable) if executable else None

    def _ensure_started(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        self._process = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=self.env,
        )

    def _request_locked(self, operation: str, arguments: dict[str, Any]) -> Any:
        self._ensure_started()
        process = self._process
        if process is None or process.stdin is None or process.stdout is None:
            raise ArtiSidecarError("Arti sidecar streams are unavailable")

        request_id = uuid.uuid4().hex
        payload = {
            "protocol_version": 1,
            "request_id": request_id,
            "operation": operation,
            "arguments": arguments,
        }
        try:
            process.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (OSError, ValueError) as exc:
            raise ArtiSidecarError("Arti sidecar communication failed") from exc
        if not line:
            raise ArtiSidecarError("Arti sidecar exited without a response")
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ArtiSidecarError("Arti sidecar returned invalid JSON") from exc
        if not isinstance(response, dict):
            raise ArtiSidecarError("Arti sidecar response must be a JSON object")
        if response.get("protocol_version") != 1:
            raise ArtiSidecarError("Arti sidecar protocol version is not supported")
        if response.get("request_id") != request_id:
            raise ArtiSidecarError("Arti sidecar response ID did not match the request")
        if not response.get("ok"):
            error = response.get("error") or {}
            raise ArtiSidecarError(str(error.get("message") or "Arti sidecar request failed"))
        return response.get("result")

    def request(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        if operation not in self._OPERATIONS:
            raise ValueError("Unsupported Arti sidecar operation")
        with self._lock:
            return self._request_locked(operation, arguments or {})

    def status(self) -> Any:
        return self.request("status")

    def start(self) -> Any:
        return self.request("start")

    def stop(self) -> Any:
        return self.request("stop")

    def close(self) -> None:
        with self._lock:
            process = self._process
            if process is None:
                return
            if process.poll() is None:
                try:
                    self._request_locked("shutdown", {})
                except ArtiSidecarError:
                    pass
                if process.stdin is not None:
                    process.stdin.close()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            self._process = None
