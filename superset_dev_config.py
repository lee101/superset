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
"""Local development config for the Devin agent feature.

Point Superset at this file via SUPERSET_CONFIG_PATH.
"""

import os

# Stable dev secret so the web server and MCP server share session signing.
# Override with SUPERSET_SECRET_KEY in the environment for anything real.
SECRET_KEY = os.environ.get(
    "SUPERSET_SECRET_KEY", "devin-superset-dev-only-not-a-real-secret"
)

# The development webpack bundle uses eval-based source maps; Talisman's CSP
# blocks 'unsafe-eval', so disable it locally (dev only - never in production).
TALISMAN_ENABLED = False

# MCP service: resolve the calling agent to the admin user in dev (no JWT/API key).
MCP_DEV_USERNAME = "admin"
MCP_RBAC_ENABLED = False  # dev convenience; admin has everything anyway

# Devin agent feature settings (read by superset/devin_agent/api.py).
DEVIN_AGENT_ENABLED = True
# Tried in order; default + sonnet-4 are frequently capacity-limited, opus is reliable.
DEVIN_AGENT_MODELS = ["opus", "claude-opus-4.6"]
DEVIN_AGENT_MCP_URL = "http://127.0.0.1:5008/mcp/"
DEVIN_AGENT_BASE_URL = "http://localhost:8088"
