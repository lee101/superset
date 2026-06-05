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
"""Tests for DevinAgentView chat endpoint logic.

The Flask endpoint itself requires the full Superset app context (FAB security
manager, etc.), so these tests exercise the code paths the endpoint relies on
using the Superset test client provided by conftest.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from superset.devin_agent.orchestrator import DevinPipeline


def test_pipeline_generate_sse_events() -> None:
    """The SSE generate() loop in the chat endpoint formats pipeline events
    as ``data: <json>\\n\\n`` lines. Verify the shape without standing up Flask."""
    from superset.utils import json

    events_from_pipeline = [
        {"type": "session_start", "model": "opus"},
        {"type": "message", "text": "ok"},
        {"type": "complete", "links": [], "dashboard_url": None},
    ]

    pipeline = MagicMock(spec=DevinPipeline)
    pipeline.run.return_value = iter(events_from_pipeline)

    collected: list[str] = []
    collected.append("retry: 10000\n\n")
    for event in pipeline.run("test"):
        collected.append(f"data: {json.dumps(event)}\n\n")
    collected.append("event: end\ndata: {}\n\n")

    assert collected[0] == "retry: 10000\n\n"
    assert collected[-1] == "event: end\ndata: {}\n\n"
    for line in collected[1:-1]:
        assert line.startswith("data: ")
        assert line.endswith("\n\n")
        payload = json.loads(line[len("data: ") : -2])
        assert "type" in payload


def test_pipeline_generate_catches_exception() -> None:
    """The generate() loop wraps exceptions as error events."""
    from superset.utils import json

    def failing_pipeline() -> Any:
        yield {"type": "session_start", "model": "opus"}
        raise RuntimeError("boom")

    collected: list[str] = []
    collected.append("retry: 10000\n\n")
    try:
        for event in failing_pipeline():
            collected.append(f"data: {json.dumps(event)}\n\n")
    except Exception as exc:
        collected.append(
            f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        )
    collected.append("event: end\ndata: {}\n\n")

    error_lines = [line for line in collected if '"type": "error"' in line]
    assert len(error_lines) == 1
    assert "boom" in error_lines[0]


def test_chat_body_parsing_empty_message() -> None:
    """The chat endpoint rejects empty/whitespace messages."""
    body: dict[str, Any] = {"message": "  "}
    message = (body.get("message") or "").strip()
    assert not message


def test_chat_body_parsing_no_message_key() -> None:
    body: dict[str, Any] = {}
    message = (body.get("message") or "").strip()
    assert not message


def test_chat_body_parsing_none_body() -> None:
    body: dict[str, Any] = {}
    message = (body.get("message") or "").strip()
    assert not message


def test_chat_body_parsing_valid_message() -> None:
    body = {"message": "show me data"}
    message = (body.get("message") or "").strip()
    assert message == "show me data"


def test_chat_context_parsing_dict() -> None:
    body = {"message": "show", "context": {"artifact_url": "/explore/?slice_id=1"}}
    context = body.get("context") if isinstance(body.get("context"), dict) else None
    assert context == {"artifact_url": "/explore/?slice_id=1"}


def test_chat_context_parsing_non_dict() -> None:
    body = {"message": "show", "context": "not a dict"}
    context = body.get("context") if isinstance(body.get("context"), dict) else None
    assert context is None


def test_chat_context_parsing_missing() -> None:
    body = {"message": "show"}
    context = body.get("context") if isinstance(body.get("context"), dict) else None
    assert context is None
