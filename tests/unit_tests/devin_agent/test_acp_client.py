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
from unittest.mock import MagicMock, patch

import pytest

from superset.devin_agent.acp_client import _normalize, ACPClient, ACPError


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
            }
        }
    )
    assert call["type"] == "tool_call"
    assert call["tool_call_id"] == "t1"
    assert call["title"] == "Called generate_chart from superset"

    update = _normalize(
        {
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "t1",
                "status": "completed",
            }
        }
    )
    assert update["type"] == "tool_update"
    assert update["status"] == "completed"


def test_normalize_ignores_unknown_and_non_dict() -> None:
    assert _normalize({"update": {"sessionUpdate": "config_option_update"}}) is None
    assert _normalize({"update": "not-a-dict"}) is None
    assert _normalize({}) is None


@patch("superset.devin_agent.acp_client.time.sleep")
@patch.object(ACPClient, "_start_once")
def test_start_retries_on_os_error(
    mock_start_once: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_start_once.side_effect = [
        OSError("spawn failed"),
        OSError("spawn failed again"),
        {"protocolVersion": 1},
    ]
    client = ACPClient(cwd="/tmp", model="opus", max_retries=3)  # noqa: S108
    result = client.start()
    assert result == {"protocolVersion": 1}
    assert mock_start_once.call_count == 3
    assert mock_sleep.call_count == 2


@patch("superset.devin_agent.acp_client.time.sleep")
@patch.object(ACPClient, "_start_once")
def test_start_raises_after_exhausting_retries(
    mock_start_once: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_start_once.side_effect = OSError("persistent failure")
    client = ACPClient(cwd="/tmp", model="opus", max_retries=3)  # noqa: S108
    with pytest.raises(ACPError, match="Failed to start ACP agent after 3 attempts"):
        client.start()
    assert mock_start_once.call_count == 3


@patch("superset.devin_agent.acp_client.time.sleep")
@patch.object(ACPClient, "_request")
def test_new_session_retries_on_transient_error(
    mock_request: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_request.side_effect = [
        ACPError("connection timeout"),
        {"sessionId": "sess-123"},
    ]
    client = ACPClient(cwd="/tmp", model="opus", max_retries=3)  # noqa: S108
    client.proc = MagicMock()
    result = client.new_session()
    assert result == "sess-123"
    assert mock_request.call_count == 2


@patch("superset.devin_agent.acp_client.time.sleep")
@patch.object(ACPClient, "_request")
def test_new_session_does_not_retry_non_transient_error(
    mock_request: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_request.side_effect = ACPError("invalid model specified")
    client = ACPClient(cwd="/tmp", model="opus", max_retries=3)  # noqa: S108
    client.proc = MagicMock()
    with pytest.raises(ACPError, match="invalid model specified"):
        client.new_session()
    assert mock_request.call_count == 1
