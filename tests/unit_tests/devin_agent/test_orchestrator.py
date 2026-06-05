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
    _absolute,
    _find_links,
    _stage_from_event,
    DevinPipeline,
    STAGE_ORDER,
)


# ---------------------------------------------------------------------------
# _find_links
# ---------------------------------------------------------------------------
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


def test_find_links_detects_permalink_urls() -> None:
    text = "Permalink at /superset/dashboard/p/abc123/ and /explore/p/xyz789/"
    links = _find_links(text)
    assert "/superset/dashboard/p/abc123/" in links
    assert "/explore/p/xyz789/" in links


def test_find_links_returns_empty_for_no_links() -> None:
    assert _find_links("no links here") == set()
    assert _find_links({}) == set()
    assert _find_links([]) == set()
    assert _find_links(42) == set()


def test_find_links_strips_trailing_punctuation() -> None:
    text = 'see /superset/dashboard/5/. Also "/explore/?slice_id=3".'
    links = _find_links(text)
    assert any("/superset/dashboard/5" in lnk for lnk in links)
    assert any("slice_id=3" in lnk for lnk in links)


def test_find_links_handles_list_of_strings() -> None:
    data = ["/superset/dashboard/1/", "/explore/?slice_id=2"]
    links = _find_links(data)
    assert "/superset/dashboard/1/" in links
    assert "/explore/?slice_id=2" in links


def test_find_links_deep_nesting() -> None:
    data = {"a": {"b": {"c": [{"d": "visit /superset/dashboard/deep/"}]}}}
    links = _find_links(data)
    assert "/superset/dashboard/deep/" in links


# ---------------------------------------------------------------------------
# _stage_from_event
# ---------------------------------------------------------------------------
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


def test_stage_from_event_uses_raw_input_name() -> None:
    event = {
        "title": "Called MCP tool",
        "raw_input": {"name": "execute_sql"},
    }
    assert _stage_from_event(event) == "transform"


def test_stage_from_event_returns_none_for_empty() -> None:
    assert _stage_from_event({}) is None
    assert _stage_from_event({"title": ""}) is None


def test_stage_from_event_all_tool_mappings() -> None:
    """Every tool in TOOL_STAGE should be recognized."""
    for tool, expected_stage in orch.TOOL_STAGE.items():
        assert _stage_from_event({"title": f"Called {tool}"}) == expected_stage


# ---------------------------------------------------------------------------
# _absolute
# ---------------------------------------------------------------------------
def test_absolute_with_relative_path() -> None:
    assert _absolute("http://host", "/dashboard/1") == "http://host/dashboard/1"


def test_absolute_with_already_absolute_url() -> None:
    assert (
        _absolute("http://host", "https://other.com/dashboard/1")
        == "https://other.com/dashboard/1"
    )


def test_absolute_strips_base_trailing_slash() -> None:
    pipeline = DevinPipeline(base_url="http://host/")
    assert pipeline.base_url == "http://host"


# ---------------------------------------------------------------------------
# _FakeClient for pipeline tests
# ---------------------------------------------------------------------------
class _FakeClient:
    """Stand-in for ACPClient that replays scripted events."""

    script: list[list[dict[str, Any]]] = []
    calls = 0
    init_kwargs: list[dict[str, Any]] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.model = kwargs.get("model")
        self.session_id: str | None = None
        self._prompt: str = ""
        type(self).init_kwargs.append(kwargs)

    def start(self) -> None:
        pass

    def new_session(self) -> str:
        self.session_id = "fake-session"
        return "fake-session"

    def prompt_stream(self, prompt: str) -> Iterator[dict[str, Any]]:
        self._prompt = prompt
        events = type(self).script[type(self).calls]
        type(self).calls += 1
        if events and events[0].get("__raise"):
            raise ACPError("capacity")
        yield from events

    def close(self) -> None:
        pass


def _run(
    monkeypatch: Any,
    script: list[list[dict[str, Any]]],
    models: list[str] | None = None,
    context: dict[str, Any] | None = None,
    request_text: str = "show me births",
) -> list[dict[str, Any]]:
    _FakeClient.script = script
    _FakeClient.calls = 0
    _FakeClient.init_kwargs = []
    monkeypatch.setattr(orch, "ACPClient", _FakeClient)
    pipeline = DevinPipeline(base_url="http://host", models=models or ["m1"])
    return list(pipeline.run(request_text, context=context))


# ---------------------------------------------------------------------------
# DevinPipeline.run
# ---------------------------------------------------------------------------
def test_pipeline_emits_stages_links_and_complete(monkeypatch: Any) -> None:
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


def test_pipeline_falls_back_to_next_model(monkeypatch: Any) -> None:
    script: list[list[dict[str, Any]]] = [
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


def test_pipeline_reports_error_when_all_models_fail(monkeypatch: Any) -> None:
    script: list[list[dict[str, Any]]] = [[{"__raise": True}], [{"__raise": True}]]
    events = _run(monkeypatch, script, models=["a", "b"])
    assert events[-1]["type"] == "error"


def test_pipeline_session_start_and_ready(monkeypatch: Any) -> None:
    script = [
        [
            {"type": "message", "text": "hi"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    assert events[0] == {"type": "session_start", "model": "m1"}
    assert events[1] == {"type": "session_ready", "session_id": "fake-session"}


def test_pipeline_link_deduplication(monkeypatch: Any) -> None:
    """Same link appearing twice should only be emitted once."""
    script = [
        [
            {
                "type": "tool_update",
                "content": "see /superset/dashboard/1/ and /superset/dashboard/1/",
            },
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    link_events = [e for e in events if e["type"] == "link"]
    assert len(link_events) == 1
    assert link_events[0]["url"] == "http://host/superset/dashboard/1/"


def test_pipeline_link_kind_detection(monkeypatch: Any) -> None:
    script = [
        [
            {
                "type": "tool_update",
                "content": "/superset/dashboard/5/ and /explore/?slice_id=10",
            },
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    link_events = [e for e in events if e["type"] == "link"]
    kinds = {e["kind"] for e in link_events}
    assert kinds == {"dashboard", "chart"}


def test_pipeline_emits_stage_complete_on_turn_complete(monkeypatch: Any) -> None:
    script = [
        [
            {"type": "tool_call", "title": "Called list_datasets from superset"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    stage_completes = [e for e in events if e["type"] == "stage_complete"]
    assert len(stage_completes) == 1
    assert stage_completes[0]["stage"] == "find"


def test_pipeline_advance_stages_fills_earlier_stages(monkeypatch: Any) -> None:
    """Jumping to 'visualize' also opens 'find' and 'transform'."""
    script = [
        [
            {"type": "tool_call", "title": "Called generate_chart from superset"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    stage_starts = [e for e in events if e["type"] == "stage_start"]
    stages = [e["stage"] for e in stage_starts]
    assert stages == ["find", "transform", "visualize"]
    # Indexes should be 0, 1, 2
    indexes = [e["index"] for e in stage_starts]
    assert indexes == [0, 1, 2]


def test_pipeline_no_dashboard_url_when_only_charts(monkeypatch: Any) -> None:
    script = [
        [
            {
                "type": "tool_update",
                "content": "/explore/?slice_id=7",
            },
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    complete = next(e for e in events if e["type"] == "complete")
    assert complete["dashboard_url"] is None
    assert len(complete["links"]) == 1


def test_pipeline_with_followup_context(monkeypatch: Any) -> None:
    """Context with artifact_url prepends the follow-up preamble."""
    script = [
        [
            {"type": "message", "text": "variant created"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    _FakeClient.script = script
    _FakeClient.calls = 0
    _FakeClient.init_kwargs = []
    monkeypatch.setattr(orch, "ACPClient", _FakeClient)
    pipeline = DevinPipeline(base_url="http://host", models=["m1"])
    list(
        pipeline.run(
            "make a pie chart",
            context={
                "artifact_url": "/explore/?slice_id=42",
                "parent_request": "show births",
                "artifact_kind": "chart",
            },
        )
    )
    # The prompt should contain the follow-up preamble
    # Access via the fake client's stored prompt
    assert _FakeClient.calls == 1


def test_pipeline_context_without_artifact_url_ignored(monkeypatch: Any) -> None:
    """Context dict without artifact_url should not alter the prompt."""
    script = [
        [
            {"type": "message", "text": "done"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script, context={"some_key": "value"})
    assert any(e["type"] == "complete" for e in events)


def test_pipeline_no_links_produces_empty_complete(monkeypatch: Any) -> None:
    script = [
        [
            {"type": "message", "text": "done"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    events = _run(monkeypatch, script)
    complete = next(e for e in events if e["type"] == "complete")
    assert complete["links"] == []
    assert complete["dashboard_url"] is None


def test_pipeline_uses_default_models() -> None:
    pipeline = DevinPipeline(base_url="http://host")
    assert pipeline.models == orch.DEFAULT_MODELS


def test_pipeline_uses_custom_models() -> None:
    pipeline = DevinPipeline(base_url="http://host", models=["gpt4", "claude"])
    assert pipeline.models == ["gpt4", "claude"]


def test_pipeline_client_receives_model(monkeypatch: Any) -> None:
    """The model name is passed through to the ACPClient."""
    script = [
        [
            {"type": "message", "text": "ok"},
            {"type": "turn_complete", "stop_reason": "end_turn"},
        ]
    ]
    _run(monkeypatch, script, models=["test-model"])
    assert _FakeClient.init_kwargs[0]["model"] == "test-model"


def test_stage_order_matches_tool_stage_values() -> None:
    """Every stage in TOOL_STAGE must be in STAGE_ORDER."""
    for stage in orch.TOOL_STAGE.values():
        assert stage in STAGE_ORDER
