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

import logging
from collections.abc import Generator
from typing import Any, Callable, Optional

import backoff

logger = logging.getLogger(__name__)


def _on_backoff(details: dict[str, Any]) -> None:
    logger.warning(
        "Retry attempt %d for %s after %.1fs",
        details["tries"],
        details["target"].__name__,
        details["wait"],
    )


def _on_giveup(details: dict[str, Any]) -> None:
    logger.error(
        "Giving up on %s after %d attempts",
        details["target"].__name__,
        details["tries"],
    )


def retry_call(  # pylint: disable=too-many-arguments
    func: Callable[..., Any],
    *args: Any,
    strategy: Callable[..., Generator[int, None, None]] = backoff.expo,
    exception: type[Exception] = Exception,
    giveup_log_level: int = logging.WARNING,
    fargs: Optional[list[Any]] = None,
    fkwargs: Optional[dict[str, Any]] = None,
    **kwargs: Any,
) -> Any:
    """
    Retry a given call with configurable backoff strategy.

    Defaults to exponential backoff. Logs each retry attempt and final giveup.
    """
    kwargs.setdefault("on_backoff", _on_backoff)
    kwargs.setdefault("on_giveup", _on_giveup)
    kwargs.setdefault("jitter", backoff.full_jitter)
    kwargs["giveup_log_level"] = giveup_log_level
    decorated = backoff.on_exception(strategy, exception, *args, **kwargs)(func)
    fargs = fargs or []
    fkwargs = fkwargs or {}
    return decorated(*fargs, **fkwargs)
