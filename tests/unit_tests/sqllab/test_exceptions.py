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
from superset.sqllab.exceptions import SqlLabException


def test_get_reason_with_reason_message():
    result = SqlLabException._get_reason(reason_message="timeout occurred")
    assert result == ": timeout occurred"


def test_get_reason_with_exception_str():
    exc = ValueError("bad value")
    result = SqlLabException._get_reason(exception=exc)
    assert result == ": bad value"


def test_get_reason_with_exception_get_message():
    class CustomError(Exception):
        def get_message(self) -> str:
            return "custom msg"

    result = SqlLabException._get_reason(exception=CustomError())
    assert result == ": custom msg"


def test_get_reason_with_exception_message_attr():
    class CustomError(Exception):
        def __init__(self) -> None:
            self.message = "attr msg"

    result = SqlLabException._get_reason(exception=CustomError())
    assert result == ": attr msg"


def test_get_reason_with_neither():
    result = SqlLabException._get_reason()
    assert result == ""


def test_get_reason_prefers_reason_message_over_exception():
    result = SqlLabException._get_reason(
        reason_message="explicit", exception=ValueError("ignored")
    )
    assert result == ": explicit"
