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
