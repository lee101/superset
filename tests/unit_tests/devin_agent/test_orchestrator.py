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
from collections.abc import Iterator
from typing import Any

from superset.devin_agent import orchestrator as orch
from superset.devin_agent.acp_client import ACPError
from superset.devin_agent.orchestrator import (
    _find_links,
    _stage_from_event,
    DevinPipeline,
)


def test_find_links_keeps_real_artifacts_only() -> None:
    text = (
        "saved chart at /explore/?slice_id=104 and dashboard "
        "/superset/dashboard/10/ but dataset link "
        "/explore/?datasource_type=table&datasource_id=2 is not a chart"
    )
    links = _find_links(text)
    assert "/explore/?slice_id=104" in links
    assert "/superset/dashboard/10/" in links
    assert not any("datasource_id" in link for link in links)


def test_find_links_walks_nested_structures() -> None:
    payload = {"content": [{"text": "see /superset/dashboard/abc-slug/"}]}
    assert "/superset/dashboard/abc-slug/" in _find_links(payload)


def test_stage_from_event_matches_freeform_titles() -> None:
    assert _stage_from_event({"title": "Called list_datasets from superset"}) == "find"
    assert (
        _stage_from_event({"title": "Called create_virtual_dataset from superset"})
        == "transform"
    )
    assert (
        _stage_from_event({"title": "Called generate_dashboard from superset"})
        == "visualize"
    )
    assert _stage_from_event({"title": "Listed MCP tools for superset"}) is None


class _FakeClient:
    """Stand-in for ACPClient that replays scripted events."""

    script: list[list[dict[str, Any]]] = []
    calls = 0

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.model = kwargs.get("model")
        self.session_id = None

    def start(self) -> None:
        pass

    def new_session(self) -> str:
        self.session_id = "fake-session"
        return self.session_id

    def prompt_stream(self, prompt: str) -> Iterator[dict[str, Any]]:
        events = type(self).script[type(self).calls]
        type(self).calls += 1
        if events and events[0].get("__raise"):
            raise ACPError("capacity")
        yield from events

    def close(self) -> None:
        pass


def _run(monkeypatch, script: list[list[dict[str, Any]]], models=None) -> list[dict]:
    _FakeClient.script = script
    _FakeClient.calls = 0
    monkeypatch.setattr(orch, "ACPClient", _FakeClient)
    pipeline = DevinPipeline(base_url="http://host", models=models or ["m1"])
    return list(pipeline.run("show me births"))


def test_pipeline_emits_stages_links_and_complete(monkeypatch) -> None:
    script = [
        [
            {"type": "tool_call", "title": "Called list_datasets from superset"},
            {"type": "tool_call", "title": "Called generate_chart from superset"},
            {
                "type": "tool_update",
                "content": "saved /explore/?slice_id=7 and /superset/dashboard/3/",
            },
            {"type": "message", "text": "done"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    types = [e["type"] for e in events]
    assert "stage_start" in types
    stages_started = {e["stage"] for e in events if e["type"] == "stage_start"}
    # generate_chart is a visualize tool, so find+transform+visualize all open.
    assert stages_started == {"find", "transform", "visualize"}
    complete = next(e for e in events if e["type"] == "complete")
    assert complete["dashboard_url"] == "http://host/superset/dashboard/3/"
    assert "http://host/explore/?slice_id=7" in complete["links"]


def test_pipeline_falls_back_to_next_model(monkeypatch) -> None:
    script = [
        [{"__raise": True}],  # first model: capacity error
        [
            {"type": "message", "text": "ok"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ],
    ]
    events = _run(monkeypatch, script, models=["busy", "good"])
    fallback = next(e for e in events if e["type"] == "model_fallback")
    assert fallback["model"] == "good"
    assert any(e["type"] == "complete" for e in events)


def test_pipeline_reports_error_when_all_models_fail(monkeypatch) -> None:
    script = [[{"__raise": True}], [{"__raise": True}]]
    events = _run(monkeypatch, script, models=["a", "b"])
    assert events[-1]["type"] == "error"
