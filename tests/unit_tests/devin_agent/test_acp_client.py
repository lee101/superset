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
from superset.devin_agent.acp_client import _normalize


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
