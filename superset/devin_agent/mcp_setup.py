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
"""Register Superset's MCP server with the Devin CLI.

Devin loads MCP servers from its own config (``devin mcp add``); the ACP
``session/new`` transport does not accept HTTP MCP servers directly. We register
the Superset MCP HTTP endpoint once (idempotently) at user scope so every Devin
session gets the chart/dashboard/dataset tools.
"""

from __future__ import annotations

import logging
import subprocess
import time

logger = logging.getLogger(__name__)

DEFAULT_SERVER_NAME = "superset"
_MAX_RETRIES = 3
_RETRY_DELAY = 2.0


def is_registered(name: str = DEFAULT_SERVER_NAME) -> bool:
    for attempt in range(_MAX_RETRIES):
        try:
            out = subprocess.run(  # noqa: S603
                ["devin", "mcp", "get", name],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=30,
            )
            return out.returncode == 0
        except (OSError, subprocess.SubprocessError) as exc:
            if attempt < _MAX_RETRIES - 1:
                logger.info(
                    "devin mcp get failed (attempt %s/%s): %s",
                    attempt + 1,
                    _MAX_RETRIES,
                    exc,
                )
                time.sleep(_RETRY_DELAY * (attempt + 1))
            else:
                logger.warning(
                    "devin mcp get failed after %s attempts: %s",
                    _MAX_RETRIES,
                    exc,
                )
    return False


def ensure_registered(
    url: str,
    name: str = DEFAULT_SERVER_NAME,
    headers: dict[str, str] | None = None,
    force: bool = False,
) -> bool:
    """Ensure a Superset MCP HTTP server is registered with Devin.

    Returns True if the server is registered after the call.
    """
    if is_registered(name) and not force:
        return True
    if force and is_registered(name):
        subprocess.run(  # noqa: S603
            ["devin", "mcp", "remove", name],  # noqa: S607
            capture_output=True,
            text=True,
        )
    cmd = ["devin", "mcp", "add", "--scope", "user", "--transport", "http", name, url]
    for key, value in (headers or {}).items():
        cmd += ["--header", f"{key}: {value}"]
    for attempt in range(_MAX_RETRIES):
        try:
            result = subprocess.run(  # noqa: S603
                cmd, capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0:
                logger.info("Registered Superset MCP server '%s' -> %s", name, url)
                return True
            if attempt < _MAX_RETRIES - 1:
                logger.info(
                    "devin mcp add failed (attempt %s/%s): %s",
                    attempt + 1,
                    _MAX_RETRIES,
                    result.stderr.strip(),
                )
                time.sleep(_RETRY_DELAY * (attempt + 1))
            else:
                logger.error(
                    "devin mcp add failed after %s attempts: %s",
                    _MAX_RETRIES,
                    result.stderr.strip(),
                )
        except (OSError, subprocess.SubprocessError) as exc:
            if attempt < _MAX_RETRIES - 1:
                logger.info(
                    "devin mcp add exception (attempt %s/%s): %s",
                    attempt + 1,
                    _MAX_RETRIES,
                    exc,
                )
                time.sleep(_RETRY_DELAY * (attempt + 1))
            else:
                logger.error(
                    "devin mcp add failed after %s attempts: %s", _MAX_RETRIES, exc
                )
    return False
