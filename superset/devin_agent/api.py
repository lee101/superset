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
from collections.abc import Iterator

from flask import current_app, request, Response, stream_with_context
from flask_appbuilder.api import expose
from flask_appbuilder.security.decorators import has_access, has_access_api

from superset import event_logger
from superset.devin_agent.mcp_setup import ensure_registered
from superset.devin_agent.orchestrator import DEFAULT_MODELS, DevinPipeline
from superset.superset_typing import FlaskResponse
from superset.utils import json
from superset.views.base import BaseSupersetView

logger = logging.getLogger(__name__)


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
        if not ensure_registered(mcp_url):
            return self.json_response(
                {"error": "Unable to register the Superset MCP server"},
                status=503,
            )

        base_url = config.get("DEVIN_AGENT_BASE_URL") or request.host_url.rstrip("/")
        models = config.get("DEVIN_AGENT_MODELS") or DEFAULT_MODELS
        pipeline = DevinPipeline(base_url=base_url, models=models)

        def generate() -> Iterator[str]:
            yield "retry: 10000\n\n"
            try:
                for event in pipeline.run(message, context=context):
                    yield f"data: {json.dumps(event)}\n\n"
            except Exception as exc:  # noqa: BLE001
                logger.exception("Devin chat stream failed")
                yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
            yield "event: end\ndata: {}\n\n"

        response = Response(
            stream_with_context(generate()), mimetype="text/event-stream"
        )
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Accel-Buffering"] = "no"  # disable proxy buffering
        return response
