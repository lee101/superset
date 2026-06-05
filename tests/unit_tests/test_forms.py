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
from superset.forms import filter_not_empty_values


def test_filter_not_empty_values_returns_none_for_none():
    assert filter_not_empty_values(None) is None


def test_filter_not_empty_values_returns_none_for_empty_list():
    assert filter_not_empty_values([]) is None


def test_filter_not_empty_values_returns_none_for_all_falsy():
    assert filter_not_empty_values(["", 0, None, False]) is None


def test_filter_not_empty_values_filters_falsy():
    result = filter_not_empty_values(["a", "", "b", None])
    assert result == ["a", "b"]


def test_filter_not_empty_values_keeps_all_truthy():
    result = filter_not_empty_values(["x", "y", "z"])
    assert result == ["x", "y", "z"]


def test_filter_not_empty_values_preserves_non_string_truthy():
    result = filter_not_empty_values([1, 2, 3])
    assert result == [1, 2, 3]
