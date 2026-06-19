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
"""Find -> Transform -> Visualize pipeline driving Devin over ACP.

Inspired by the AskFelix staged pipeline (find data, transform data, visualize
data), but instead of bespoke plotting code each phase is executed by the Devin
agent using Superset's own MCP tools to inspect data, build virtual datasets,
generate charts, and assemble a dashboard.

The work is sent as one phased prompt (fewer turns = less exposure to transient
model-capacity errors, and the agent keeps full context). Visible phase progress
is derived from which MCP tools the agent calls. Following AskFelix's
preferred/fallback model pattern, the whole turn is retried against the next
model when one is capacity-limited.
"""

from __future__ import annotations

import logging
import re
import tempfile
import time
from collections.abc import Iterator
from typing import Any

from superset.devin_agent.acp_client import ACPClient, ACPError

logger = logging.getLogger(__name__)

# Default + sonnet are frequently capacity-limited; opus variants are reliable.
DEFAULT_MODELS = ["opus", "claude-opus-4.6"]

STAGE_ORDER = ["find", "transform", "visualize"]

# MCP tool -> pipeline stage, so the UI shows progress within a single turn.
TOOL_STAGE = {
    "list_datasets": "find",
    "get_dataset_info": "find",
    "list_databases": "find",
    "get_database_info": "find",
    "get_instance_info": "find",
    "get_schema": "find",
    "query_dataset": "find",
    "execute_sql": "transform",
    "create_virtual_dataset": "transform",
    "save_sql_query": "transform",
    "generate_chart": "visualize",
    "update_chart": "visualize",
    "add_chart_to_existing_dashboard": "visualize",
    "generate_dashboard": "visualize",
    "generate_explore_link": "visualize",
}

FOLLOWUP_PREAMBLE = """This is a FOLLOW-UP request to create a VARIANT of an \
existing visualization the user already built.

Original request: {parent_request}
Existing {artifact_kind} to base the variant on: {artifact_url}

Extract the id from that URL (slice_id for a chart, the trailing number/slug for a \
dashboard) and call get_chart_info or get_dashboard_info to understand it. Then \
create a NEW chart that is a variant per the follow-up instruction - do NOT modify \
the original. Save the new chart and add it to a dashboard (reuse the existing \
dashboard when it makes sense, otherwise create a new one).
"""

PROMPT_TEMPLATE = """You are a data analyst agent in Apache Superset. Do \
everything THROUGH Superset's MCP tools ONLY - no files, shell, or on-disk code.

Work through three phases, narrating each:

PHASE 1 FIND: use get_instance_info, list_databases, list_datasets, \
get_dataset_info, get_schema to locate the dataset(s) and columns that answer \
the request. Preview with query_dataset or execute_sql if useful.

PHASE 2 TRANSFORM: if the answer needs aggregation, joins, filtering or \
reshaping no existing dataset provides, write SQL, validate with execute_sql, \
then create_virtual_dataset. Skip if an existing dataset suffices.

PHASE 3 VISUALIZE: build chart(s) with generate_chart (save_chart=true, \
sensible types), then combine them with generate_dashboard, titled for the \
request.

Keep messages concise. End your final reply with the dashboard URL on its own \
line prefixed exactly "DASHBOARD_URL: " and each chart URL prefixed "CHART_URL: ".

USER REQUEST: {request}"""

# Real artifacts only: a saved dashboard, a saved chart (slice_id), or a short
# permalink. Dataset "explore" links (datasource_type=...&datasource_id=...) are
# intentionally excluded - they point at a dataset, not a created chart.
_DASHBOARD_RE = re.compile(r"/superset/dashboard/[\w-]+/?")
_EXPLORE_RE = re.compile(r"/explore/\?[^\s\"'<>]*?slice_id=\d+")
_PERMALINK_RE = re.compile(r"/(?:superset/dashboard|explore)/p/[\w-]+/?")


class DevinPipeline:
    """Runs the find/transform/visualize pipeline for one user request."""

    def __init__(
        self,
        base_url: str,
        models: list[str] | None = None,
        cwd: str | None = None,
        max_retries: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.models = models or DEFAULT_MODELS
        self.cwd = cwd or tempfile.mkdtemp(prefix="devin-superset-")
        self.max_retries = max_retries

    def run(
        self, request: str, context: dict[str, Any] | None = None
    ) -> Iterator[dict[str, Any]]:
        """Drive the agent, yielding normalized events. Falls back across models.

        When ``context`` is supplied (a follow-up referencing an existing chart or
        dashboard), the agent is asked to build a variant of that artifact.
        """
        prompt = PROMPT_TEMPLATE.format(request=request)
        if context and context.get("artifact_url"):
            prompt = (
                FOLLOWUP_PREAMBLE.format(
                    parent_request=context.get("parent_request", "(none)"),
                    artifact_kind=context.get("artifact_kind", "chart"),
                    artifact_url=context.get("artifact_url", ""),
                )
                + "\n\n"
                + prompt
            )
        last_error: str | None = None
        for model_index, model in enumerate(self.models):
            if model_index:
                yield {"type": "model_fallback", "model": model, "reason": last_error}
            try:
                yield from self._run_once(prompt, model)
                return
            except ACPError as exc:
                last_error = str(exc)
                logger.warning("Model %s failed: %s", model, exc)
                continue
        yield {"type": "error", "message": last_error or "All models failed"}

    def _start_client(self, model: str) -> ACPClient:
        """Start an ACP client with retries on the session setup handshake."""
        client = ACPClient(cwd=self.cwd, model=model, max_retries=self.max_retries)
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                client.start()
                client.new_session()
                return client
            except ACPError as exc:
                last_exc = exc
                logger.warning(
                    "Session setup failed (attempt %s/%s): %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                client.close()
                if attempt < self.max_retries:
                    time.sleep(min(2**attempt, 10))
                    client = ACPClient(
                        cwd=self.cwd,
                        model=model,
                        max_retries=self.max_retries,
                    )
        raise ACPError(
            f"Session setup failed after {self.max_retries} attempts: {last_exc}"
        )

    def _run_once(self, prompt: str, model: str) -> Iterator[dict[str, Any]]:
        seen_links: set[str] = set()
        reached: set[str] = set()
        client: ACPClient | None = None
        try:
            yield {"type": "session_start", "model": model}
            client = self._start_client(model)
            yield {"type": "session_ready", "session_id": client.session_id}

            for event in client.prompt_stream(prompt):
                # Derive visible phase progress from tool usage.
                if event["type"] == "tool_call":
                    stage = _stage_from_event(event)
                    if stage:
                        event["stage"] = stage
                        yield from self._advance_stages(stage, reached)
                yield from self._emit_links(event, seen_links)
                if event["type"] == "turn_complete":
                    for stage in STAGE_ORDER:
                        if stage in reached:
                            yield {"type": "stage_complete", "stage": stage}
                    continue
                yield event

            dashboard = next((u for u in seen_links if "/dashboard/" in u), None)
            yield {
                "type": "complete",
                "links": [_absolute(self.base_url, u) for u in sorted(seen_links)],
                "dashboard_url": _absolute(self.base_url, dashboard)
                if dashboard
                else None,
            }
        finally:
            if client is not None:
                client.close()

    def _advance_stages(
        self, stage: str, reached: set[str]
    ) -> Iterator[dict[str, Any]]:
        """Emit stage_start for this stage and any earlier ones not yet seen."""
        target = STAGE_ORDER.index(stage)
        for i in range(target + 1):
            name = STAGE_ORDER[i]
            if name not in reached:
                reached.add(name)
                yield {"type": "stage_start", "stage": name, "index": i}

    def _emit_links(
        self, event: dict[str, Any], seen: set[str]
    ) -> Iterator[dict[str, Any]]:
        for raw in _find_links(event):
            if raw in seen:
                continue
            seen.add(raw)
            kind = "dashboard" if "/dashboard/" in raw else "chart"
            yield {
                "type": "link",
                "kind": kind,
                "url": _absolute(self.base_url, raw),
                "stage": event.get("stage"),
            }


def _stage_from_event(event: dict[str, Any]) -> str | None:
    """Map a tool_call to a pipeline stage by spotting a known tool name.

    Devin phrases tool titles freely (e.g. "Called generate_chart from
    superset"), so we scan the title and raw input for any known tool name
    rather than relying on an exact format.
    """
    haystack = str(event.get("title") or "")
    raw = event.get("raw_input")
    if isinstance(raw, dict):
        haystack += " " + str(raw.get("name") or "")
    for tool, stage in TOOL_STAGE.items():
        if tool in haystack:
            return stage
    return None


def _find_links(obj: Any) -> set[str]:
    """Recursively pull dashboard/chart URLs out of any nested structure."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, str):
            for pattern in (_DASHBOARD_RE, _EXPLORE_RE, _PERMALINK_RE):
                found.update(m.rstrip(".,)\"'") for m in pattern.findall(value))
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk(obj)
    return found


def _absolute(base_url: str, path: str) -> str:
    if path.startswith("http"):
        return path
    return f"{base_url}{path}"
