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
import subprocess
from unittest.mock import MagicMock, patch

from superset.devin_agent.mcp_setup import (
    DEFAULT_SERVER_NAME,
    ensure_registered,
    is_registered,
)


# ---------------------------------------------------------------------------
# is_registered
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_returns_true_when_found(mock_run: MagicMock) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    assert is_registered() is True
    mock_run.assert_called_once_with(
        ["devin", "mcp", "get", DEFAULT_SERVER_NAME],
        capture_output=True,
        text=True,
        timeout=30,
    )


@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_returns_false_when_not_found(mock_run: MagicMock) -> None:
    mock_run.return_value = MagicMock(returncode=1)
    assert is_registered() is False


@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_returns_false_on_os_error(mock_run: MagicMock) -> None:
    mock_run.side_effect = OSError("devin not found")
    assert is_registered() is False


@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_returns_false_on_subprocess_error(
    mock_run: MagicMock,
) -> None:
    mock_run.side_effect = subprocess.SubprocessError("timeout")
    assert is_registered() is False


@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_custom_name(mock_run: MagicMock) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    assert is_registered("custom-server") is True
    args = mock_run.call_args[0][0]
    assert args[-1] == "custom-server"


# ---------------------------------------------------------------------------
# ensure_registered — already registered
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=True)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_skips_when_already_registered(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    assert ensure_registered("http://localhost:5008/mcp/") is True
    mock_run.assert_not_called()


# ---------------------------------------------------------------------------
# ensure_registered — needs registration
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=False)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_registers_when_missing(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    assert ensure_registered("http://localhost:5008/mcp/") is True
    cmd = mock_run.call_args[0][0]
    assert cmd == [
        "devin",
        "mcp",
        "add",
        "--scope",
        "user",
        "--transport",
        "http",
        DEFAULT_SERVER_NAME,
        "http://localhost:5008/mcp/",
    ]


@patch("superset.devin_agent.mcp_setup.is_registered", return_value=False)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_returns_false_on_failure(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=1, stderr="error msg")
    assert ensure_registered("http://localhost:5008/mcp/") is False


# ---------------------------------------------------------------------------
# ensure_registered — with headers
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=False)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_passes_headers(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    ensure_registered(
        "http://localhost:5008/mcp/",
        headers={"Authorization": "Bearer tok123"},
    )
    cmd = mock_run.call_args[0][0]
    assert "--header" in cmd
    header_idx = cmd.index("--header")
    assert cmd[header_idx + 1] == "Authorization: Bearer tok123"


# ---------------------------------------------------------------------------
# ensure_registered — force re-registration
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.subprocess.run")
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=True)
def test_ensure_registered_force_removes_then_adds(
    mock_is_reg: MagicMock, mock_run: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    assert ensure_registered("http://localhost:5008/mcp/", force=True) is True
    # First call should be 'remove', second should be 'add'
    calls = mock_run.call_args_list
    assert len(calls) == 2
    remove_cmd = calls[0][0][0]
    assert remove_cmd == ["devin", "mcp", "remove", DEFAULT_SERVER_NAME]
    add_cmd = calls[1][0][0]
    assert "add" in add_cmd


# ---------------------------------------------------------------------------
# ensure_registered — custom server name
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=False)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_custom_name(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    ensure_registered("http://localhost/mcp/", name="my-server")
    cmd = mock_run.call_args[0][0]
    assert "my-server" in cmd
    mock_is_reg.assert_called_with("my-server")


# ---------------------------------------------------------------------------
# ensure_registered — multiple headers
# ---------------------------------------------------------------------------
@patch("superset.devin_agent.mcp_setup.is_registered", return_value=False)
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_multiple_headers(
    mock_run: MagicMock, mock_is_reg: MagicMock
) -> None:
    mock_run.return_value = MagicMock(returncode=0)
    ensure_registered(
        "http://localhost/mcp/",
        headers={"Authorization": "Bearer tok", "X-Custom": "val"},
    )
    cmd = mock_run.call_args[0][0]
    header_indices = [i for i, c in enumerate(cmd) if c == "--header"]
    assert len(header_indices) == 2
