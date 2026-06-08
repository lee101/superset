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
import time
import uuid
from contextlib import nullcontext
from inspect import isclass
from typing import Any, Optional
from unittest.mock import call, Mock, patch

import pytest
from pytest_mock import MockerFixture
from sqlalchemy.exc import SQLAlchemyError

from superset.utils import decorators
from superset.utils.backports import StrEnum


class ResponseValues(StrEnum):
    FAIL = "fail"
    WARN = "warn"
    OK = "ok"


def test_debounce() -> None:
    mock = Mock()

    @decorators.debounce()
    def myfunc(arg1: int, arg2: int, kwarg1: str = "abc", kwarg2: int = 2) -> int:
        mock(arg1, kwarg1)
        return arg1 + arg2 + kwarg2

    # should be called only once when arguments don't change
    myfunc(1, 1)
    myfunc(1, 1)
    result = myfunc(1, 1)
    mock.assert_called_once_with(1, "abc")
    assert result == 4

    # kwarg order shouldn't matter
    myfunc(1, 0, kwarg2=2, kwarg1="haha")
    result = myfunc(1, 0, kwarg1="haha", kwarg2=2)
    mock.assert_has_calls([call(1, "abc"), call(1, "haha")])
    assert result == 3


@pytest.mark.parametrize(
    "response_value, expected_exception, expected_result",
    [
        (ResponseValues.OK, None, "custom.prefix.ok"),
        (ResponseValues.FAIL, ValueError, "custom.prefix.error"),
        (ResponseValues.WARN, FileNotFoundError, "custom.prefix.warn"),
    ],
)
def test_statsd_gauge(
    response_value: str, expected_exception: Optional[Exception], expected_result: str
) -> None:
    @decorators.statsd_gauge("custom.prefix")
    def my_func(response: ResponseValues, *args: Any, **kwargs: Any) -> str:
        if response == ResponseValues.FAIL:
            raise ValueError("Error")
        if response == ResponseValues.WARN:
            raise FileNotFoundError("Not found")
        return "OK"

    with patch("superset.extensions.stats_logger_manager.instance.gauge") as mock:
        cm = (
            pytest.raises(expected_exception)
            if isclass(expected_exception) and issubclass(expected_exception, Exception)
            else nullcontext()
        )

        with cm:
            my_func(response_value, 1, 2)
            mock.assert_called_once_with(expected_result, 1)


@patch("superset.utils.decorators.g")
def test_context_decorator(flask_g_mock) -> None:
    @decorators.logs_context()
    def myfunc(*args, **kwargs) -> str:
        return "test"

    @decorators.logs_context(slice_id=1, dashboard_id=1, execution_id=uuid.uuid4())
    def myfunc_with_kwargs(*args, **kwargs) -> str:
        return "test"

    @decorators.logs_context(bad_context=1)
    def myfunc_with_dissallowed_kwargs(*args, **kwargs) -> str:
        return "test"

    @decorators.logs_context(
        context_func=lambda *args, **kwargs: {"slice_id": kwargs["chart_id"]}
    )
    def myfunc_with_context(*args, **kwargs) -> str:
        return "test"

    ### should not add any data to the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc(1, 1)
    assert flask_g_mock.logs_context == {}

    ### should add dashboard_id to the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc(1, 1, dashboard_id=1)
    assert flask_g_mock.logs_context == {"dashboard_id": 1}

    ### should add slice_id to the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc(1, 1, slice_id=1)
    assert flask_g_mock.logs_context == {"slice_id": 1}

    ### should add execution_id to the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc(1, 1, execution_id=1)
    assert flask_g_mock.logs_context == {"execution_id": 1}

    ### should add all three to the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc(1, 1, dashboard_id=1, slice_id=1, execution_id=1)
    assert flask_g_mock.logs_context == {
        "dashboard_id": 1,
        "slice_id": 1,
        "execution_id": 1,
    }

    ### should overwrite existing values in the global.logs_context scope
    flask_g_mock.logs_context = {"dashboard_id": 2, "slice_id": 2, "execution_id": 2}
    myfunc(1, 1, dashboard_id=3, slice_id=3, execution_id=3)
    assert flask_g_mock.logs_context == {
        "dashboard_id": 3,
        "slice_id": 3,
        "execution_id": 3,
    }

    ### Test when g.logs_context already exists
    flask_g_mock.logs_context = {"slice_id": 2, "dashboard_id": 2}
    args = (3, 4)
    kwargs = {"slice_id": 3, "dashboard_id": 3}
    myfunc(*args, **kwargs)
    assert flask_g_mock.logs_context == {"slice_id": 3, "dashboard_id": 3}

    ### Test when kwargs contain additional keys
    flask_g_mock.logs_context = {}
    args = (1, 2)
    kwargs = {
        "slice_id": 1,
        "dashboard_id": 1,
        "dataset_id": 1,
        "execution_id": 1,
        "report_schedule_id": 1,
        "extra_key": 1,
    }
    myfunc(*args, **kwargs)
    assert flask_g_mock.logs_context == {
        "slice_id": 1,
        "dashboard_id": 1,
        "dataset_id": 1,
        "execution_id": 1,
        "report_schedule_id": 1,
    }

    ### should not add a value that does not exist in the global.logs_context scope
    flask_g_mock.logs_context = {}
    myfunc_with_dissallowed_kwargs()
    assert flask_g_mock.logs_context == {}

    ### should be able to add values to the decorator function directly
    flask_g_mock.logs_context = {}
    myfunc_with_kwargs()
    assert flask_g_mock.logs_context["dashboard_id"] == 1
    assert flask_g_mock.logs_context["slice_id"] == 1
    assert isinstance(flask_g_mock.logs_context["execution_id"], uuid.UUID)

    ### should be able to add values to the decorator function directly
    # and it will overwrite any kwargs passed into the decorated function
    flask_g_mock.logs_context = {}
    myfunc_with_kwargs(execution_id=4)

    assert flask_g_mock.logs_context["dashboard_id"] == 1
    assert flask_g_mock.logs_context["slice_id"] == 1
    assert isinstance(flask_g_mock.logs_context["execution_id"], uuid.UUID)

    ### should be able to pass a callable context to the decorator
    flask_g_mock.logs_context = {}
    myfunc_with_context(chart_id=1)
    assert flask_g_mock.logs_context == {"slice_id": 1}

    ### Test when context_func returns additional keys
    # it should use the context_func values
    flask_g_mock.logs_context = {}
    args = (1, 2)
    kwargs = {"slice_id": 1, "dashboard_id": 1}

    @decorators.logs_context(
        context_func=lambda *args, **kwargs: {
            "slice_id": 2,
            "dashboard_id": 2,
            "dataset_id": 2,
            "execution_id": 2,
            "report_schedule_id": 2,
            "extra_key": 2,
        }
    )
    def myfunc_with_extra_keys_context(*args, **kwargs) -> str:
        return "test"

    myfunc_with_extra_keys_context(
        *args,
        **kwargs,
    )
    assert flask_g_mock.logs_context == {
        "slice_id": 2,
        "dashboard_id": 2,
        "dataset_id": 2,
        "execution_id": 2,
        "report_schedule_id": 2,
    }

    ### Test when context_func does not return a dictionary
    flask_g_mock.logs_context = {}

    @decorators.logs_context(context_func=lambda: "foo")  # type: ignore
    def myfunc_with_bad_return_value() -> str:
        return "test"

    myfunc_with_bad_return_value()
    assert flask_g_mock.logs_context == {}

    ### Test when context_func is not callable
    flask_g_mock.logs_context = {}

    @decorators.logs_context(context_func="foo")  # type: ignore
    def context_func_not_callable() -> str:
        return "test"

    context_func_not_callable()
    assert flask_g_mock.logs_context == {}


class ListHandler(logging.Handler):
    """
    Simple logging handler that stores records in a list.
    """

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.log_records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.log_records.append(record)

    def reset(self) -> None:
        self.log_records = []


def test_suppress_logging() -> None:
    """
    Test the `suppress_logging` decorator.
    """
    handler = ListHandler()
    logger = logging.getLogger("test-logger")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)

    def func() -> None:
        logger.error("error")
        logger.critical("critical")

    func()
    assert len(handler.log_records) == 2

    handler.log_records = []
    decorated = decorators.suppress_logging("test-logger")(func)
    decorated()
    assert len(handler.log_records) == 1
    assert handler.log_records[0].levelname == "CRITICAL"

    handler.log_records = []
    decorated = decorators.suppress_logging("test-logger", logging.CRITICAL + 1)(func)
    decorated()
    assert len(handler.log_records) == 0


def test_transacation_commit(mocker: MockerFixture) -> None:
    """
    Test the `transaction` decorator when the function completes successfully.
    """
    db = mocker.patch("superset.db")

    @decorators.transaction()
    def func() -> int:
        return 42

    result = func()
    assert result == 42
    db.session.commit.assert_called_once()


def test_transacation_rollback(mocker: MockerFixture) -> None:
    """
    Test the `transaction` decorator when the function raises an exception.
    """
    db = mocker.patch("superset.db")

    @decorators.transaction()
    def func() -> None:
        raise ValueError("error")

    with pytest.raises(ValueError, match="error"):
        func()
    db.session.commit.assert_not_called()
    db.session.rollback.assert_called_once()


def test_transacation_nested(mocker: MockerFixture) -> None:
    """
    Test the `transaction` decorator when the function is nested.
    """
    db = mocker.patch("superset.db")

    @decorators.transaction()
    def func() -> int:
        return 42

    @decorators.transaction()
    def nested() -> int:
        func()  # should not commit
        raise ValueError("error")

    with pytest.raises(ValueError, match="error"):
        nested()
    db.session.commit.assert_not_called()
    db.session.rollback.assert_called_once()


# ---------------------------------------------------------------------------
# arghash
# ---------------------------------------------------------------------------


def test_arghash_same_args_same_hash() -> None:
    assert decorators.arghash((1, 2), {"a": 3}) == decorators.arghash((1, 2), {"a": 3})


def test_arghash_different_args_different_hash() -> None:
    assert decorators.arghash((1,), {"a": 1}) != decorators.arghash((2,), {"a": 1})


def test_arghash_kwarg_order_irrelevant() -> None:
    h1 = decorators.arghash((), {"b": 2, "a": 1})
    h2 = decorators.arghash((), {"a": 1, "b": 2})
    assert h1 == h2


def test_arghash_empty() -> None:
    assert decorators.arghash((), {}) == decorators.arghash((), {})


# ---------------------------------------------------------------------------
# _filter_context
# ---------------------------------------------------------------------------


def test_filter_context_keeps_allowed_keys() -> None:
    result = decorators._filter_context(
        {
            "slice_id": 1,
            "dashboard_id": 2,
            "dataset_id": 3,
            "execution_id": 4,
            "report_schedule_id": 5,
        }
    )
    assert result == {
        "slice_id": 1,
        "dashboard_id": 2,
        "dataset_id": 3,
        "execution_id": 4,
        "report_schedule_id": 5,
    }


def test_filter_context_strips_disallowed_keys() -> None:
    result = decorators._filter_context({"slice_id": 1, "bad_key": 99})
    assert result == {"slice_id": 1}


def test_filter_context_strips_none_values() -> None:
    result = decorators._filter_context({"slice_id": None, "dashboard_id": 2})
    assert result == {"dashboard_id": 2}


def test_filter_context_empty_mapping() -> None:
    assert decorators._filter_context({}) == {}


# ---------------------------------------------------------------------------
# stats_timing
# ---------------------------------------------------------------------------


def test_stats_timing() -> None:
    mock_logger = Mock()
    with decorators.stats_timing("my_key", mock_logger) as start:
        assert isinstance(start, float)
    mock_logger.timing.assert_called_once()
    call_args = mock_logger.timing.call_args
    assert call_args[0][0] == "my_key"
    assert call_args[0][1] >= 0


def test_stats_timing_on_exception() -> None:
    mock_logger = Mock()
    with pytest.raises(ValueError, match="boom"):
        with decorators.stats_timing("err_key", mock_logger):
            raise ValueError("boom")
    mock_logger.timing.assert_called_once()
    assert mock_logger.timing.call_args[0][0] == "err_key"


# ---------------------------------------------------------------------------
# on_error
# ---------------------------------------------------------------------------


def test_on_error_catches_and_reraises() -> None:
    ex = SQLAlchemyError("db fail")
    with pytest.raises(SQLAlchemyError):
        decorators.on_error(ex)


def test_on_error_catches_without_reraise() -> None:
    ex = SQLAlchemyError("db fail")
    # reraise=None means the exception is silently swallowed
    decorators.on_error(ex, reraise=None)


def test_on_error_propagates_uncaught() -> None:
    ex = RuntimeError("unexpected")
    with pytest.raises(RuntimeError, match="unexpected"):
        decorators.on_error(ex)


def test_on_error_logs_exception_attribute() -> None:
    ex = SQLAlchemyError("db fail")
    ex.exception = "inner error"
    with patch("superset.utils.decorators.logger") as mock_log:
        with pytest.raises(SQLAlchemyError):
            decorators.on_error(ex)
        mock_log.exception.assert_called_once_with("inner error")


# ---------------------------------------------------------------------------
# on_security_exception
# ---------------------------------------------------------------------------


def test_on_security_exception() -> None:
    mock_self = Mock()
    mock_self.response.return_value = "forbidden"
    ex = Exception("no access")
    result = decorators.on_security_exception(mock_self, ex)
    assert result == "forbidden"
    mock_self.response.assert_called_once_with(403, message="no access")


# ---------------------------------------------------------------------------
# statsd_gauge — prefix fallback to __name__
# ---------------------------------------------------------------------------


def test_statsd_gauge_uses_function_name_as_prefix() -> None:
    @decorators.statsd_gauge()
    def my_special_func() -> str:
        return "OK"

    with patch("superset.extensions.stats_logger_manager.instance.gauge") as mock:
        my_special_func()
        mock.assert_called_once_with("my_special_func.ok", 1)


# ---------------------------------------------------------------------------
# debounce — custom duration re-executes after expiry
# ---------------------------------------------------------------------------


def test_debounce_reexecutes_after_duration() -> None:
    call_count = Mock()

    @decorators.debounce(duration=0.05)
    def counter(x: int) -> int:
        call_count()
        return x

    counter(1)
    assert call_count.call_count == 1

    # Within duration window — should return cached result
    counter(1)
    assert call_count.call_count == 1

    # After the duration has elapsed
    time.sleep(0.06)
    counter(1)
    assert call_count.call_count == 2


# ---------------------------------------------------------------------------
# suppress_logging — root logger (None)
# ---------------------------------------------------------------------------


def test_suppress_logging_root_logger() -> None:
    handler = ListHandler()
    root = logging.getLogger(None)
    original_level = root.getEffectiveLevel()
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)
    try:
        with decorators.suppress_logging(None):
            root.warning("suppressed")
            root.critical("also suppressed by default level")
        assert len(handler.log_records) == 1
        assert handler.log_records[0].levelname == "CRITICAL"
    finally:
        root.removeHandler(handler)
        root.setLevel(original_level)


# ---------------------------------------------------------------------------
# @wraps preservation — decorators should preserve __name__ and __doc__
# ---------------------------------------------------------------------------


def test_statsd_gauge_preserves_function_metadata() -> None:
    @decorators.statsd_gauge("prefix")
    def documented_func() -> None:
        """This is a docstring."""

    assert documented_func.__name__ == "documented_func"
    assert documented_func.__doc__ == "This is a docstring."


def test_debounce_preserves_function_metadata() -> None:
    @decorators.debounce()
    def documented_func() -> None:
        """Debounce docstring."""

    assert documented_func.__name__ == "documented_func"
    assert documented_func.__doc__ == "Debounce docstring."


@patch("superset.utils.decorators.g")
def test_logs_context_preserves_function_metadata(flask_g_mock: Mock) -> None:
    flask_g_mock.logs_context = {}

    @decorators.logs_context()
    def documented_func() -> None:
        """Logs context docstring."""

    assert documented_func.__name__ == "documented_func"
    assert documented_func.__doc__ == "Logs context docstring."


def test_transaction_preserves_function_metadata(mocker: MockerFixture) -> None:
    mocker.patch("superset.db")

    @decorators.transaction()
    def documented_func() -> None:
        """Transaction docstring."""

    assert documented_func.__name__ == "documented_func"
    assert documented_func.__doc__ == "Transaction docstring."
