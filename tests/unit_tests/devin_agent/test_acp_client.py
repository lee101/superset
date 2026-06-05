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
import queue
import threading
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from superset.devin_agent.acp_client import (
    _normalize,
    _RetryableError,
    _text,
    ACPClient,
    ACPError,
)
from superset.utils import json


# ---------------------------------------------------------------------------
# _normalize
# ---------------------------------------------------------------------------
def test_normalize_thought_and_message() -> None:
    thought = _normalize(
        {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"text": "hm"}}}
    )
    assert thought == {"type": "thought", "text": "hm"}

    message = _normalize(
        {"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": "hi"}}}
    )
    assert message == {"type": "message", "text": "hi"}


def test_normalize_tool_call_and_update() -> None:
    call = _normalize(
        {
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "t1",
                "title": "Called generate_chart from superset",
                "status": "in_progress",
                "rawInput": {"name": "generate_chart"},
            }
        }
    )
    assert call is not None
    assert call["type"] == "tool_call"
    assert call["tool_call_id"] == "t1"
    assert call["title"] == "Called generate_chart from superset"
    assert call["raw_input"] == {"name": "generate_chart"}

    update = _normalize(
        {
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "t1",
                "status": "completed",
            }
        }
    )
    assert update is not None
    assert update["type"] == "tool_update"
    assert update["status"] == "completed"


def test_normalize_plan() -> None:
    entries = [{"step": "find data"}, {"step": "build chart"}]
    result = _normalize({"update": {"sessionUpdate": "plan", "entries": entries}})
    assert result is not None
    assert result["type"] == "plan"
    assert result["entries"] == entries


def test_normalize_usage() -> None:
    result = _normalize(
        {"update": {"sessionUpdate": "usage_update", "used": 1234, "size": 5000}}
    )
    assert result is not None
    assert result["type"] == "usage"
    assert result["used"] == 1234
    assert result["size"] == 5000


def test_normalize_ignores_unknown_and_non_dict() -> None:
    assert _normalize({"update": {"sessionUpdate": "config_option_update"}}) is None
    assert _normalize({"update": "not-a-dict"}) is None
    assert _normalize({}) is None


def test_normalize_tool_call_fallback_title_from_kind() -> None:
    """When title is absent, kind is used as fallback."""
    result = _normalize(
        {
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "t2",
                "kind": "mcp_tool_call",
                "status": "in_progress",
            }
        }
    )
    assert result is not None
    assert result["title"] == "mcp_tool_call"


def test_normalize_tool_update_includes_content_and_raw_output() -> None:
    result = _normalize(
        {
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "t3",
                "status": "completed",
                "title": "generate_chart",
                "content": "chart created at /explore/?slice_id=42",
                "rawOutput": {"chartId": 42},
            }
        }
    )
    assert result is not None
    assert result["content"] == "chart created at /explore/?slice_id=42"
    assert result["raw_output"] == {"chartId": 42}


# ---------------------------------------------------------------------------
# _text helper
# ---------------------------------------------------------------------------
def test_text_extracts_from_dict() -> None:
    assert _text({"content": {"text": "hello"}}) == "hello"


def test_text_returns_empty_for_missing_text_key() -> None:
    assert _text({"content": {}}) == ""


def test_text_returns_empty_for_non_dict_content() -> None:
    assert _text({"content": "plain string"}) == ""


def test_text_returns_empty_for_missing_content() -> None:
    assert _text({}) == ""


# ---------------------------------------------------------------------------
# ACPClient.__init__
# ---------------------------------------------------------------------------
def test_client_init_defaults() -> None:
    client = ACPClient()
    assert client.cmd == ["devin", "acp"]
    assert client.cwd == "."
    assert client.start_timeout == 60.0
    assert client.max_retries == 4
    assert client.proc is None
    assert client.session_id is None
    assert not client._closed


def test_client_init_sets_model_env() -> None:
    client = ACPClient(model="opus")
    assert client.env["DEVIN_MODEL"] == "opus"


def test_client_init_without_model_preserves_env() -> None:
    client = ACPClient(env={"FOO": "bar"})
    assert client.env["FOO"] == "bar"
    assert "DEVIN_MODEL" not in client.env


def test_client_init_custom_cmd_and_cwd() -> None:
    client = ACPClient(cmd=["my-agent", "run"], cwd="/home/ubuntu/agent")
    assert client.cmd == ["my-agent", "run"]
    assert client.cwd == "/home/ubuntu/agent"


# ---------------------------------------------------------------------------
# ACPClient._next_id
# ---------------------------------------------------------------------------
def test_next_id_increments() -> None:
    client = ACPClient()
    assert client._next_id() == 1
    assert client._next_id() == 2
    assert client._next_id() == 3


def test_next_id_thread_safe() -> None:
    client = ACPClient()
    ids: list[int] = []
    lock = threading.Lock()

    def grab_ids() -> None:
        for _ in range(100):
            i = client._next_id()
            with lock:
                ids.append(i)

    threads = [threading.Thread(target=grab_ids) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(ids) == 400
    assert len(set(ids)) == 400  # all unique


# ---------------------------------------------------------------------------
# ACPClient._handle_agent_request
# ---------------------------------------------------------------------------
def test_handle_permission_request_chooses_allow() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    written: list[dict[str, Any]] = []
    client.proc.stdin = MagicMock()

    def capture_write(line: str) -> None:
        written.append(json.loads(line))

    client.proc.stdin.write = capture_write
    client.proc.stdin.flush = MagicMock()

    client._handle_agent_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "session/request_permission",
            "params": {
                "options": [
                    {"optionId": "deny_always", "kind": "deny_always"},
                    {"optionId": "allow", "kind": "allow_once"},
                    {"optionId": "allow_always", "kind": "allow_always"},
                ]
            },
        }
    )
    assert len(written) == 1
    result = written[0]["result"]
    assert result["outcome"]["outcome"] == "selected"
    assert result["outcome"]["optionId"] == "allow"


def test_handle_permission_request_first_option_fallback() -> None:
    """When no option has 'allow' in it, picks the first."""
    client = ACPClient()
    client.proc = MagicMock()
    written: list[dict[str, Any]] = []

    def capture_write(line: str) -> None:
        written.append(json.loads(line))

    client.proc.stdin = MagicMock()
    client.proc.stdin.write = capture_write
    client.proc.stdin.flush = MagicMock()

    client._handle_agent_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "session/request_permission",
            "params": {
                "options": [
                    {"optionId": "opt1", "kind": "something"},
                    {"optionId": "opt2", "kind": "something_else"},
                ]
            },
        }
    )
    assert written[0]["result"]["outcome"]["optionId"] == "opt1"


def test_handle_permission_request_empty_options() -> None:
    """With no options, defaults to 'allow'."""
    client = ACPClient()
    client.proc = MagicMock()
    written: list[dict[str, Any]] = []

    def capture_write(line: str) -> None:
        written.append(json.loads(line))

    client.proc.stdin = MagicMock()
    client.proc.stdin.write = capture_write
    client.proc.stdin.flush = MagicMock()

    client._handle_agent_request(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "session/request_permission",
            "params": {"options": []},
        }
    )
    assert written[0]["result"]["outcome"]["optionId"] == "allow"


def test_handle_non_permission_request_returns_empty() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    written: list[dict[str, Any]] = []

    def capture_write(line: str) -> None:
        written.append(json.loads(line))

    client.proc.stdin = MagicMock()
    client.proc.stdin.write = capture_write
    client.proc.stdin.flush = MagicMock()

    client._handle_agent_request(
        {
            "jsonrpc": "2.0",
            "id": 20,
            "method": "fs/readTextFile",
            "params": {"path": "/some/file"},
        }
    )
    assert written[0]["result"] == {}


# ---------------------------------------------------------------------------
# ACPClient.prompt_stream without session
# ---------------------------------------------------------------------------
def test_prompt_stream_without_session_raises() -> None:
    client = ACPClient()
    with pytest.raises(ACPError, match="new_session"):
        list(client.prompt_stream("hello"))


# ---------------------------------------------------------------------------
# ACPClient._drain
# ---------------------------------------------------------------------------
def test_drain_timeout_raises() -> None:
    client = ACPClient()
    client._inbox = queue.Queue()
    with pytest.raises(ACPError, match="Timed out"):
        list(client._drain(pid=1, timeout=0.01))


def test_drain_process_exit_raises() -> None:
    client = ACPClient()
    client._inbox = queue.Queue()
    client._inbox.put({"__type": "process_exit"})
    with pytest.raises(ACPError, match="process exited"):
        list(client._drain(pid=1, timeout=1.0))


def test_drain_retryable_error() -> None:
    client = ACPClient()
    client._inbox = queue.Queue()
    client._inbox.put(
        {
            "__type": "response",
            "id": 1,
            "error": {
                "message": "model overloaded",
                "data": {"cognition.ai/retryable": True},
            },
        }
    )
    with pytest.raises(_RetryableError, match="model overloaded"):
        list(client._drain(pid=1, timeout=1.0))


def test_drain_non_retryable_error() -> None:
    client = ACPClient()
    client._inbox = queue.Queue()
    client._inbox.put(
        {
            "__type": "response",
            "id": 1,
            "error": {"message": "bad request"},
        }
    )
    with pytest.raises(ACPError, match="bad request"):
        list(client._drain(pid=1, timeout=1.0))


def test_drain_skips_mismatched_response_ids() -> None:
    client = ACPClient()
    client._inbox = queue.Queue()
    # Put a response for a different id, then the real one
    client._inbox.put({"__type": "response", "id": 99, "result": {"junk": True}})
    client._inbox.put(
        {
            "__type": "response",
            "id": 1,
            "result": {"stopReason": "end_turn", "usage": {"tokens": 500}},
        }
    )
    events = list(client._drain(pid=1, timeout=1.0))
    assert len(events) == 1
    assert events[0]["type"] == "turn_complete"
    assert events[0]["stop_reason"] == "end_turn"
    assert events[0]["usage"] == {"tokens": 500}


def test_drain_yields_normalized_notifications() -> None:
    """Notifications are normalized and yielded before the response."""
    client = ACPClient()
    client._inbox = queue.Queue()
    client._inbox.put(
        {
            "__type": "notification",
            "params": {
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"text": "thinking…"},
                }
            },
        }
    )
    client._inbox.put(
        {"__type": "response", "id": 5, "result": {"stopReason": "end_turn"}}
    )
    events = list(client._drain(pid=5, timeout=1.0))
    assert events[0] == {"type": "message", "text": "thinking…"}
    assert events[1]["type"] == "turn_complete"


def test_drain_skips_none_normalized_events() -> None:
    """Unknown notification types are skipped, not yielded."""
    client = ACPClient()
    client._inbox = queue.Queue()
    client._inbox.put(
        {
            "__type": "notification",
            "params": {"update": {"sessionUpdate": "unknown_kind"}},
        }
    )
    client._inbox.put(
        {"__type": "response", "id": 1, "result": {"stopReason": "end_turn"}}
    )
    events = list(client._drain(pid=1, timeout=1.0))
    assert len(events) == 1
    assert events[0]["type"] == "turn_complete"


# ---------------------------------------------------------------------------
# ACPClient._request
# ---------------------------------------------------------------------------
def test_request_timeout_raises() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.stdin = MagicMock()
    client._inbox = queue.Queue()
    with pytest.raises(ACPError, match="Timed out"):
        client._request("initialize", {}, timeout=0.01)


def test_request_process_exit_raises() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.stdin = MagicMock()
    client._inbox = queue.Queue()
    client._inbox.put({"__type": "process_exit"})
    with pytest.raises(ACPError, match="ACP agent exited"):
        client._request("initialize", {}, timeout=1.0)


def test_request_error_response_raises() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.stdin = MagicMock()
    client._inbox = queue.Queue()
    client._inbox.put({"__type": "response", "id": 1, "error": "something broke"})
    with pytest.raises(ACPError, match="initialize failed"):
        client._request("initialize", {}, timeout=1.0)


def test_request_success() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.stdin = MagicMock()
    client._inbox = queue.Queue()
    client._inbox.put({"__type": "response", "id": 1, "result": {"protocolVersion": 1}})
    result = client._request("initialize", {}, timeout=1.0)
    assert result == {"protocolVersion": 1}


def test_request_skips_notifications() -> None:
    """Notifications before the response are discarded in _request."""
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.stdin = MagicMock()
    client._inbox = queue.Queue()
    # Put a notification, then the response
    client._inbox.put({"__type": "notification", "method": "session/update"})
    client._inbox.put({"__type": "response", "id": 1, "result": {"ok": True}})
    result = client._request("initialize", {}, timeout=1.0)
    assert result == {"ok": True}


# ---------------------------------------------------------------------------
# ACPClient.close
# ---------------------------------------------------------------------------
def test_close_terminates_running_process() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.poll.return_value = None  # still running
    client.close()
    client.proc.terminate.assert_called_once()
    assert client._closed


def test_close_kills_on_terminate_timeout() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.poll.return_value = None
    client.proc.wait.side_effect = Exception("timed out")
    client.close()
    client.proc.kill.assert_called_once()


def test_close_no_op_when_already_exited() -> None:
    client = ACPClient()
    client.proc = MagicMock()
    client.proc.poll.return_value = 0  # already exited
    client.close()
    client.proc.terminate.assert_not_called()


def test_close_no_op_without_proc() -> None:
    client = ACPClient()
    client.close()  # should not raise
    assert client._closed


# ---------------------------------------------------------------------------
# ACPClient context manager
# ---------------------------------------------------------------------------
def test_context_manager_calls_start_and_close() -> None:
    client = ACPClient()
    with (
        patch.object(client, "start") as mock_start,
        patch.object(client, "close") as mock_close,
    ):
        with client:
            mock_start.assert_called_once()
        mock_close.assert_called_once()
