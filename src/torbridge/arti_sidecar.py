"""Local JSONL client for the managed Arti Rust sidecar."""
from __future__ import annotations

import json
import os
import queue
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
        response_timeout: float = 5.0,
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
        if response_timeout <= 0:
            raise ValueError("Arti sidecar response timeout must be positive")
        self.response_timeout = response_timeout
        self.env = os.environ.copy()
        if env:
            self.env.update(env)
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._responses: queue.Queue[str | None] | None = None
        self._reader_thread: threading.Thread | None = None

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
        responses: queue.Queue[str | None] = queue.Queue()
        self._responses = responses
        self._reader_thread = threading.Thread(
            target=self._read_responses,
            args=(self._process.stdout, responses),
            name="torbridge-arti-sidecar-reader",
            daemon=True,
        )
        self._reader_thread.start()

    @staticmethod
    def _read_responses(stream, responses: queue.Queue[str | None]) -> None:
        try:
            for line in stream:
                responses.put(line)
        finally:
            responses.put(None)

    def _terminate_process_locked(self) -> None:
        process = self._process
        self._process = None
        self._responses = None
        self._reader_thread = None
        if process is None:
            return
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass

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
        except (OSError, ValueError) as exc:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar communication failed") from exc
        responses = self._responses
        if responses is None:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar response channel is unavailable")
        try:
            line = responses.get(timeout=self.response_timeout)
        except queue.Empty as exc:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar response timed out") from exc
        if not line:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar exited without a response")
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar returned invalid JSON") from exc
        if not isinstance(response, dict):
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar response must be a JSON object")
        if response.get("protocol_version") != 1:
            self._terminate_process_locked()
            raise ArtiSidecarError("Arti sidecar protocol version is not supported")
        if response.get("request_id") != request_id:
            self._terminate_process_locked()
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
                    self._terminate_process_locked()
                    return
                if process.stdin is not None:
                    try:
                        process.stdin.close()
                    except (OSError, ValueError):
                        pass
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=3)
            self._process = None
            self._responses = None
            self._reader_thread = None
