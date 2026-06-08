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
import pytest
from marshmallow import ValidationError

from superset.sqllab.schemas import (
    EstimateQueryCostSchema,
    ExecutePayloadSchema,
    FormatQueryPayloadSchema,
)


def test_estimate_query_cost_schema_valid():
    schema = EstimateQueryCostSchema()
    data = schema.load({"database_id": 1, "sql": "SELECT 1"})
    assert data["database_id"] == 1
    assert data["sql"] == "SELECT 1"


def test_estimate_query_cost_schema_missing_required():
    schema = EstimateQueryCostSchema()
    with pytest.raises(ValidationError) as exc_info:
        schema.load({"database_id": 1})
    assert "sql" in exc_info.value.messages


def test_estimate_query_cost_schema_optional_fields():
    schema = EstimateQueryCostSchema()
    data = schema.load(
        {
            "database_id": 1,
            "sql": "SELECT 1",
            "catalog": "my_catalog",
            "schema": "public",
            "template_params": {"key": "value"},
        }
    )
    assert data["catalog"] == "my_catalog"
    assert data["schema"] == "public"
    assert data["template_params"] == {"key": "value"}


def test_format_query_payload_schema_valid():
    schema = FormatQueryPayloadSchema()
    data = schema.load({"sql": "SELECT 1"})
    assert data["sql"] == "SELECT 1"


def test_format_query_payload_schema_missing_sql():
    schema = FormatQueryPayloadSchema()
    with pytest.raises(ValidationError) as exc_info:
        schema.load({})
    assert "sql" in exc_info.value.messages


def test_format_query_payload_schema_with_engine():
    schema = FormatQueryPayloadSchema()
    data = schema.load({"sql": "SELECT 1", "engine": "presto"})
    assert data["engine"] == "presto"


def test_execute_payload_schema_valid_minimal():
    schema = ExecutePayloadSchema()
    data = schema.load({"database_id": 1, "sql": "SELECT 1"})
    assert data["database_id"] == 1
    assert data["sql"] == "SELECT 1"


def test_execute_payload_schema_missing_database_id():
    schema = ExecutePayloadSchema()
    with pytest.raises(ValidationError) as exc_info:
        schema.load({"sql": "SELECT 1"})
    assert "database_id" in exc_info.value.messages


def test_execute_payload_schema_full():
    schema = ExecutePayloadSchema()
    data = schema.load(
        {
            "database_id": 1,
            "sql": "SELECT 1",
            "client_id": "abc123",
            "queryLimit": 100,
            "sql_editor_id": "editor1",
            "catalog": "cat",
            "schema": "public",
            "tab": "Tab 1",
            "select_as_cta": False,
            "runAsync": True,
            "expand_data": True,
        }
    )
    assert data["client_id"] == "abc123"
    assert data["queryLimit"] == 100
    assert data["runAsync"] is True
