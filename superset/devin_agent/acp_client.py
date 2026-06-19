# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""Minimal synchronous ACP (Agent Client Protocol) client for the Devin CLI.

Speaks JSON-RPC 2.0 over the stdio of ``devin acp``. A background reader thread
parses incoming lines: it answers agent->client requests inline (auto-approving
permission prompts) and forwards notifications/responses to a queue that the
calling thread drains. ``prompt_stream`` yields normalized events as they arrive
so a Flask SSE endpoint can relay them to the browser in real time.
"""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import threading
import time
from collections.abc import Iterator
from typing import Any

from superset.utils import json

logger = logging.getLogger(__name__)

# session/update payloads we surface to callers, keyed by sessionUpdate kind.
_THOUGHT = "agent_thought_chunk"
_MESSAGE = "agent_message_chunk"
_TOOL_CALL = "tool_call"
_TOOL_UPDATE = "tool_call_update"
_PLAN = "plan"
_USAGE = "usage_update"


class ACPError(RuntimeError):
    """Raised when the ACP agent fails to start or returns an error."""


class _RetryableError(Exception):
    """Internal: a retryable agent error (e.g. transient model capacity)."""

    def __init__(self, message: str, *, agent_died: bool = False) -> None:
        super().__init__(message)
        self.message = message
        # When the agent subprocess is gone we must respawn before retrying.
        self.agent_died = agent_died


# Substrings marking a transient failure worth retrying/reconnecting rather than
# surfacing to the user (network blips, capacity limits, gateway hiccups).
_TRANSIENT_MARKERS = (
    "network error",
    "timeout",
    "timed out",
    "connection",
    "econnreset",
    "econnrefused",
    "socket hang up",
    "overloaded",
    "temporarily unavailable",
    "rate limit",
    "too many requests",
    "502",
    "503",
    "504",
    "429",
)


def _is_transient(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _TRANSIENT_MARKERS)


class ACPClient:
    """A single ``devin acp`` subprocess and one ACP conversation."""

    def __init__(
        self,
        cmd: list[str] | None = None,
        cwd: str = ".",
        env: dict[str, str] | None = None,
        model: str | None = None,
        start_timeout: float = 60.0,
        max_retries: int = 4,
    ) -> None:
        self.cmd = cmd or ["devin", "acp"]
        self.cwd = cwd
        self.env = dict(env) if env is not None else dict(os.environ)
        if model:
            self.env["DEVIN_MODEL"] = model
        self.start_timeout = start_timeout
        self.max_retries = max_retries
        self.proc: subprocess.Popen[str] | None = None
        self.session_id: str | None = None
        self._inbox: queue.Queue[dict[str, Any]] = queue.Queue()
        self._id = 0
        self._id_lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._closed = False

    # ----- lifecycle -------------------------------------------------------
    def start(self) -> dict[str, Any]:
        """Spawn the agent and complete the ACP ``initialize`` handshake.

        Retries subprocess spawning and the initialize handshake on transient
        failures (e.g. the CLI binary is temporarily busy or the handshake
        times out).
        """
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                self.proc = subprocess.Popen(  # noqa: S603
                    self.cmd,
                    cwd=self.cwd,
                    env=self.env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
                self._reader = threading.Thread(target=self._read_loop, daemon=True)
                self._reader.start()
                return self._request(
                    "initialize",
                    {
                        "protocolVersion": 1,
                        "clientCapabilities": {
                            "fs": {"readTextFile": False, "writeTextFile": False},
                            "terminal": False,
                        },
                    },
                    timeout=self.start_timeout,
                )
            except (ACPError, OSError) as exc:
                last_exc = exc
                logger.warning(
                    "ACP start failed (attempt %s/%s): %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                self._cleanup_proc()
                if attempt < self.max_retries:
                    time.sleep(min(2**attempt, 10))
        raise ACPError(
            f"Failed to start ACP agent after {self.max_retries} attempts: {last_exc}"
        )

    def _cleanup_proc(self) -> None:
        """Terminate the subprocess if still running."""
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                if self.proc:
                    self.proc.kill()
        self.proc = None

    def new_session(self, mcp_servers: list[dict[str, Any]] | None = None) -> str:
        """Open a session; returns the agent-assigned session id.

        Retries on transient failures with exponential backoff.
        """
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                result = self._request(
                    "session/new",
                    {"cwd": self.cwd, "mcpServers": mcp_servers or []},
                    timeout=self.start_timeout,
                )
                sid: str = result["sessionId"]
                self.session_id = sid
                return sid
            except ACPError as exc:
                last_exc = exc
                if _is_transient(str(exc)) or "timed out" in str(exc).lower():
                    logger.warning(
                        "session/new failed (attempt %s/%s): %s",
                        attempt,
                        self.max_retries,
                        exc,
                    )
                    if attempt < self.max_retries:
                        time.sleep(min(2**attempt, 10))
                    continue
                raise
        raise ACPError(
            f"Failed to open session after {self.max_retries} attempts: {last_exc}"
        )

    def _reconnect(self) -> None:
        """Respawn the agent subprocess and open a fresh session.

        Used when the launched agent dies mid-turn. The new session loses the
        prior conversation, so the caller re-sends the full prompt; the phased
        prompt is self-contained, so the agent simply restarts the work.
        """
        logger.info("Reconnecting to ACP agent")
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            if self.proc:
                self.proc.kill()
        # Drop any stale frames (e.g. the old process_exit sentinel).
        self._inbox = queue.Queue()
        self.start()
        self.new_session()

    def close(self) -> None:
        self._closed = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self.proc.kill()

    def __enter__(self) -> ACPClient:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ----- prompting -------------------------------------------------------
    def prompt_stream(
        self, text: str, timeout: float = 1800.0
    ) -> Iterator[dict[str, Any]]:
        """Send a prompt and yield normalized events until the turn ends.

        Yields dicts shaped like ``{"type": ..., ...}``. The final event is
        ``{"type": "turn_complete", "stop_reason": ...}``.
        """
        if not self.session_id:
            raise ACPError("new_session() must be called before prompt_stream()")
        attempt = 0
        while True:
            attempt += 1
            try:
                pid = self._send(
                    "session/prompt",
                    {
                        "sessionId": self.session_id,
                        "prompt": [{"type": "text", "text": text}],
                    },
                )
                yield from self._drain(pid, timeout)
                return
            except (_RetryableError, BrokenPipeError, OSError) as exc:
                died = isinstance(exc, _RetryableError) and exc.agent_died
                died = died or isinstance(exc, (BrokenPipeError, OSError))
                message = getattr(exc, "message", str(exc))
                if attempt > self.max_retries:
                    raise ACPError(message) from exc
                delay = min(2**attempt, 20)
                logger.info(
                    "ACP retryable error (agent_died=%s), retry %s in %ss: %s",
                    died,
                    attempt,
                    delay,
                    message,
                )
                yield {
                    "type": "retry",
                    "attempt": attempt,
                    "message": message,
                    "reconnecting": died,
                }
                time.sleep(delay)
                if died or self.proc is None or self.proc.poll() is not None:
                    # The agent it launched is gone; respawn and reopen a session
                    # before re-sending the prompt.
                    self._reconnect()

    def _drain(self, pid: int, timeout: float) -> Iterator[dict[str, Any]]:
        while True:
            try:
                msg = self._inbox.get(timeout=timeout)
            except queue.Empty as exc:
                raise ACPError("Timed out waiting for agent response") from exc

            if msg.get("__type") == "process_exit":
                raise _RetryableError("ACP agent process exited", agent_died=True)
            if msg.get("__type") == "response":
                if msg.get("id") != pid:
                    continue
                err = msg.get("error")
                if err:
                    flagged = isinstance(err, dict) and (err.get("data") or {}).get(
                        "cognition.ai/retryable"
                    )
                    message = (
                        err.get("message", "") if isinstance(err, dict) else str(err)
                    )
                    if flagged or _is_transient(message or str(err)):
                        raise _RetryableError(message or "retryable error")
                    raise ACPError(str(err))
                result = msg.get("result") or {}
                yield {
                    "type": "turn_complete",
                    "stop_reason": result.get("stopReason"),
                    "usage": result.get("usage"),
                }
                return

            event = _normalize(msg.get("params") or {})
            if event:
                yield event

    # ----- low level -------------------------------------------------------
    def _next_id(self) -> int:
        with self._id_lock:
            self._id += 1
            return self._id

    def _write(self, obj: dict[str, Any]) -> None:
        assert self.proc is not None
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def _send(self, method: str, params: dict[str, Any]) -> int:
        pid = self._next_id()
        self._write({"jsonrpc": "2.0", "id": pid, "method": method, "params": params})
        return pid

    def _request(
        self, method: str, params: dict[str, Any], timeout: float = 120.0
    ) -> dict[str, Any]:
        """Send a request and block until its response, discarding notifications."""
        pid = self._send(method, params)
        while True:
            try:
                msg = self._inbox.get(timeout=timeout)
            except queue.Empty as exc:
                raise ACPError(f"Timed out on {method}") from exc
            if msg.get("__type") == "process_exit":
                raise ACPError(f"ACP agent exited while waiting on {method}")
            if msg.get("__type") == "response" and msg.get("id") == pid:
                if msg.get("error"):
                    raise ACPError(f"{method} failed: {msg['error']}")
                return msg.get("result") or {}
            # notifications emitted before the response (e.g. session/new) ignored

    def _read_loop(self) -> None:
        assert self.proc is not None
        assert self.proc.stdout is not None
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    logger.debug("ACP non-JSON line: %s", line[:200])
                    continue
                method = msg.get("method")
                if method and "id" in msg:
                    self._handle_agent_request(msg)
                elif method:
                    msg["__type"] = "notification"
                    self._inbox.put(msg)
                else:
                    msg["__type"] = "response"
                    self._inbox.put(msg)
        except Exception as exc:  # noqa: BLE001
            if not self._closed:
                logger.warning("ACP reader stopped: %s", exc)
        finally:
            self._inbox.put({"__type": "process_exit"})

    def _handle_agent_request(self, msg: dict[str, Any]) -> None:
        """Answer agent->client requests. Auto-approve permissions; deny fs/term."""
        method = msg.get("method")
        rid = msg["id"]
        if method == "session/request_permission":
            options = (msg.get("params") or {}).get("options", [])
            chosen = options[0]["optionId"] if options else "allow"
            for opt in options:
                blob = (opt.get("optionId", "") + opt.get("kind", "")).lower()
                if "allow" in blob and "always" not in blob:
                    chosen = opt["optionId"]
                    break
            self._write(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {"outcome": {"outcome": "selected", "optionId": chosen}},
                }
            )
        else:
            # fs/terminal and anything else we did not advertise: empty result.
            self._write({"jsonrpc": "2.0", "id": rid, "result": {}})


def _normalize(params: dict[str, Any]) -> dict[str, Any] | None:
    """Translate a raw ``session/update`` payload to a UI-friendly event."""
    update = params.get("update")
    if not isinstance(update, dict):
        return None
    kind = update.get("sessionUpdate")
    if kind == _THOUGHT:
        return {"type": "thought", "text": _text(update)}
    if kind == _MESSAGE:
        return {"type": "message", "text": _text(update)}
    if kind == _TOOL_CALL:
        return {
            "type": "tool_call",
            "tool_call_id": update.get("toolCallId"),
            "title": update.get("title") or update.get("kind"),
            "status": update.get("status"),
            "raw_input": update.get("rawInput"),
        }
    if kind == _TOOL_UPDATE:
        return {
            "type": "tool_update",
            "tool_call_id": update.get("toolCallId"),
            "status": update.get("status"),
            "title": update.get("title"),
            "content": update.get("content"),
            "raw_output": update.get("rawOutput"),
        }
    if kind == _PLAN:
        return {"type": "plan", "entries": update.get("entries")}
    if kind == _USAGE:
        return {
            "type": "usage",
            "used": update.get("used"),
            "size": update.get("size"),
        }
    return None


def _text(update: dict[str, Any]) -> str:
    content = update.get("content") or {}
    if isinstance(content, dict):
        return content.get("text", "")
    return ""
