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
"""Flask view + SSE chat endpoint for the Devin data agent."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from flask import current_app, g, request, Response, stream_with_context
from flask_appbuilder.api import expose
from flask_appbuilder.security.decorators import has_access, has_access_api

from superset import db, event_logger
from superset.devin_agent.mcp_setup import ensure_registered
from superset.devin_agent.models import DevinChat
from superset.devin_agent.orchestrator import DEFAULT_MODELS, DevinPipeline
from superset.superset_typing import FlaskResponse
from superset.utils import json
from superset.views.base import BaseSupersetView

logger = logging.getLogger(__name__)


def _derive_title(turns: list[dict[str, Any]]) -> str:
    """Use the first non-empty user prompt as the chat title."""
    for turn in turns:
        prompt = (turn.get("prompt") or "").strip()
        if prompt:
            return prompt[:255]
    return "New chat"


def _try_register_mcp(mcp_url: str, retries: int) -> bool:
    """Attempt MCP registration with retries."""
    for attempt in range(1, retries + 1):
        if ensure_registered(mcp_url):
            return True
        logger.warning("MCP registration attempt %s/%s failed", attempt, retries)
    return False


class DevinAgentView(BaseSupersetView):
    """Serves the Felix/Devin agent SPA page and its streaming chat endpoint."""

    route_base = "/devin"
    class_permission_name = "DevinAgent"

    @expose("/", methods=["GET"])
    @has_access
    def root(self) -> FlaskResponse:
        """Render the SPA shell; the React router mounts the chat page."""
        return self.render_app_template()

    @expose("/api/chat", methods=["POST"])
    @has_access_api
    @event_logger.log_this
    def chat(self) -> FlaskResponse:
        """Run the find->transform->visualize pipeline, streaming SSE events."""
        body = request.get_json(force=True, silent=True) or {}
        message = (body.get("message") or "").strip()
        if not message:
            return self.json_response({"error": "message is required"}, status=400)
        context = body.get("context") if isinstance(body.get("context"), dict) else None

        config = current_app.config
        mcp_url = config.get("DEVIN_AGENT_MCP_URL", "http://127.0.0.1:5008/mcp/")
        mcp_retries = int(config.get("DEVIN_AGENT_MCP_RETRIES", 3))
        if not _try_register_mcp(mcp_url, mcp_retries):
            return self.json_response(
                {"error": "Unable to register the Superset MCP server"},
                status=503,
            )

        base_url = config.get("DEVIN_AGENT_BASE_URL") or request.host_url.rstrip("/")
        models = config.get("DEVIN_AGENT_MODELS") or DEFAULT_MODELS
        pipeline = DevinPipeline(base_url=base_url, models=models)

        # Run the pipeline in a worker thread feeding a queue, so the SSE
        # generator can emit heartbeats during long silences (e.g. the visualize
        # phase) and proxies don't idle-timeout the connection.
        heartbeat = config.get("DEVIN_AGENT_HEARTBEAT_SECONDS", 15)

        def generate() -> Iterator[str]:
            yield "retry: 10000\n\n"
            events: queue.Queue[Any] = queue.Queue()
            done = object()

            def worker() -> None:
                try:
                    for event in pipeline.run(message, context=context):
                        events.put(event)
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Devin chat stream failed")
                    events.put({"type": "error", "message": str(exc)})
                finally:
                    events.put(done)

            threading.Thread(target=worker, daemon=True).start()
            while True:
                try:
                    event = events.get(timeout=heartbeat)
                except queue.Empty:
                    yield ": keepalive\n\n"  # SSE comment; ignored by the client
                    continue
                if event is done:
                    break
                yield f"data: {json.dumps(event)}\n\n"
            yield "event: end\ndata: {}\n\n"

        response = Response(
            stream_with_context(generate()), mimetype="text/event-stream"
        )
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Accel-Buffering"] = "no"  # disable proxy buffering
        return response

    # --- Saved chats -----------------------------------------------------
    # Per-user transcripts so /devin/<id> reloads history and re-renders its
    # charts. A chat is owned by its creator; queries are scoped accordingly.

    def _owned(self, chat_id: str) -> DevinChat | None:
        try:
            key = UUID(hex=chat_id)
        except ValueError:
            return None
        return (
            db.session.query(DevinChat)
            .filter_by(uuid=key, created_by_fk=g.user.id)
            .one_or_none()
        )

    @expose("/api/chats", methods=["GET"])
    @has_access_api
    def list_chats(self) -> FlaskResponse:
        """List the current user's saved chats, most recently changed first."""
        chats = (
            db.session.query(DevinChat)
            .filter_by(created_by_fk=g.user.id)
            .order_by(DevinChat.changed_on.desc())
            .all()
        )
        return self.json_response({"result": [c.to_summary() for c in chats]})

    @expose("/api/chats", methods=["POST"])
    @has_access_api
    def create_chat(self) -> FlaskResponse:
        """Create a saved chat from a transcript; returns its id."""
        body = request.get_json(force=True, silent=True) or {}
        raw_turns = body.get("turns")
        turns: list[dict[str, Any]] = raw_turns if isinstance(raw_turns, list) else []
        chat = DevinChat(
            title=(body.get("title") or _derive_title(turns))[:255],
            data=json.dumps(turns),
        )
        db.session.add(chat)
        db.session.commit()
        return self.json_response({"id": chat.uuid.hex}, status=201)

    @expose("/api/chats/<chat_id>", methods=["GET"])
    @has_access_api
    def get_chat(self, chat_id: str) -> FlaskResponse:
        """Return a saved chat's full transcript."""
        chat = self._owned(chat_id)
        if chat is None:
            return self.json_response({"error": "Not found"}, status=404)
        return self.json_response(chat.to_dict())

    @expose("/api/chats/<chat_id>", methods=["PUT"])
    @has_access_api
    def save_chat(self, chat_id: str) -> FlaskResponse:
        """Replace a saved chat's transcript (autosave after each turn)."""
        chat = self._owned(chat_id)
        if chat is None:
            return self.json_response({"error": "Not found"}, status=404)
        body = request.get_json(force=True, silent=True) or {}
        raw_turns = body.get("turns")
        turns: list[dict[str, Any]] = raw_turns if isinstance(raw_turns, list) else []
        chat.data = json.dumps(turns)
        chat.title = (body.get("title") or _derive_title(turns))[:255]
        db.session.commit()
        return self.json_response({"id": chat.uuid.hex})

    @expose("/api/chats/<chat_id>", methods=["DELETE"])
    @has_access_api
    def delete_chat(self, chat_id: str) -> FlaskResponse:
        """Delete one of the current user's saved chats."""
        chat = self._owned(chat_id)
        if chat is None:
            return self.json_response({"error": "Not found"}, status=404)
        db.session.delete(chat)
        db.session.commit()
        return self.json_response({"id": chat_id})
