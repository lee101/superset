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

from superset.devin_agent.mcp_setup import ensure_registered, is_registered


@patch("superset.devin_agent.mcp_setup.time.sleep")
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_retries_on_os_error(
    mock_run: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_run.side_effect = [
        OSError("spawn failed"),
        OSError("spawn failed again"),
        MagicMock(returncode=0),
    ]
    assert is_registered("superset") is True
    assert mock_run.call_count == 3
    assert mock_sleep.call_count == 2


@patch("superset.devin_agent.mcp_setup.time.sleep")
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_is_registered_gives_up_after_max_retries(
    mock_run: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_run.side_effect = OSError("persistent failure")
    assert is_registered("superset") is False
    assert mock_run.call_count == 3


@patch("superset.devin_agent.mcp_setup.time.sleep")
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_retries_on_nonzero_exit(
    mock_run: MagicMock, mock_sleep: MagicMock
) -> None:
    # First call: is_registered returns False (not found)
    # Subsequent calls: mcp add fails twice then succeeds
    mock_run.side_effect = [
        MagicMock(returncode=1),  # is_registered -> False
        MagicMock(returncode=1, stderr="transient error"),  # add attempt 1
        MagicMock(returncode=1, stderr="transient error"),  # add attempt 2
        MagicMock(returncode=0),  # add attempt 3
    ]
    assert ensure_registered("http://localhost:5008/mcp/") is True
    assert mock_run.call_count == 4


@patch("superset.devin_agent.mcp_setup.time.sleep")
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_retries_on_subprocess_error(
    mock_run: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_run.side_effect = [
        MagicMock(returncode=1),  # is_registered -> False
        subprocess.TimeoutExpired(cmd="devin", timeout=60),
        MagicMock(returncode=0),  # add succeeds on retry
    ]
    assert ensure_registered("http://localhost:5008/mcp/") is True
    assert mock_run.call_count == 3


@patch("superset.devin_agent.mcp_setup.time.sleep")
@patch("superset.devin_agent.mcp_setup.subprocess.run")
def test_ensure_registered_fails_after_exhausting_retries(
    mock_run: MagicMock, mock_sleep: MagicMock
) -> None:
    mock_run.side_effect = [
        MagicMock(returncode=1),  # is_registered -> False
        MagicMock(returncode=1, stderr="error1"),
        MagicMock(returncode=1, stderr="error2"),
        MagicMock(returncode=1, stderr="error3"),
    ]
    assert ensure_registered("http://localhost:5008/mcp/") is False
    assert mock_run.call_count == 4
