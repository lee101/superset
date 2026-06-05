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
from superset.common.db_query_status import QueryStatus
from superset.sqllab.utils import apply_display_max_row_configuration_if_require


def test_apply_display_max_row_truncates_when_exceeded():
    sql_results: dict = {
        "status": QueryStatus.SUCCESS,
        "query": {"rows": 10},
        "data": list(range(10)),
    }
    result = apply_display_max_row_configuration_if_require(sql_results, 5)
    assert len(result["data"]) == 5
    assert result["displayLimitReached"] is True


def test_apply_display_max_row_no_truncation_when_within_limit():
    sql_results: dict = {
        "status": QueryStatus.SUCCESS,
        "query": {"rows": 3},
        "data": list(range(3)),
    }
    result = apply_display_max_row_configuration_if_require(sql_results, 5)
    assert len(result["data"]) == 3
    assert "displayLimitReached" not in result


def test_apply_display_max_row_no_truncation_on_failure():
    sql_results: dict = {
        "status": QueryStatus.FAILED,
        "query": {"rows": 10},
        "data": list(range(10)),
    }
    result = apply_display_max_row_configuration_if_require(sql_results, 5)
    assert len(result["data"]) == 10
    assert "displayLimitReached" not in result


def test_apply_display_max_row_exact_limit():
    sql_results: dict = {
        "status": QueryStatus.SUCCESS,
        "query": {"rows": 5},
        "data": list(range(5)),
    }
    result = apply_display_max_row_configuration_if_require(sql_results, 5)
    assert len(result["data"]) == 5
    assert "displayLimitReached" not in result
