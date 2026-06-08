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
from superset.errors import (
    ERROR_TYPES_TO_ISSUE_CODES_MAPPING,
    ErrorLevel,
    ISSUE_CODES,
    SupersetError,
    SupersetErrorType,
)


def test_superset_error_type_values_match_names():
    for member in SupersetErrorType:
        assert member.value == member.name


def test_error_level_values():
    assert ErrorLevel.INFO == "info"
    assert ErrorLevel.WARNING == "warning"
    assert ErrorLevel.ERROR == "error"


def test_issue_codes_all_integers():
    for code, _message in ISSUE_CODES.items():
        assert isinstance(code, int)


def test_error_types_mapping_keys_are_valid():
    for error_type in ERROR_TYPES_TO_ISSUE_CODES_MAPPING:
        assert isinstance(error_type, SupersetErrorType)


def test_error_types_mapping_values_reference_existing_issue_codes():
    for error_type, codes in ERROR_TYPES_TO_ISSUE_CODES_MAPPING.items():
        for code in codes:
            assert code in ISSUE_CODES, (
                f"Issue code {code} for {error_type} not found in ISSUE_CODES"
            )


def test_superset_error_post_init_adds_issue_codes():
    error = SupersetError(
        message="test",
        error_type=SupersetErrorType.GENERIC_DB_ENGINE_ERROR,
        level=ErrorLevel.ERROR,
    )
    assert error.extra is not None
    assert "issue_codes" in error.extra
    codes = [ic["code"] for ic in error.extra["issue_codes"]]
    assert 1002 in codes


def test_superset_error_post_init_no_issue_codes_for_unmapped_type():
    error = SupersetError(
        message="test",
        error_type=SupersetErrorType.FRONTEND_CSRF_ERROR,
        level=ErrorLevel.WARNING,
    )
    assert error.extra is None


def test_superset_error_post_init_preserves_existing_extra():
    error = SupersetError(
        message="test",
        error_type=SupersetErrorType.GENERIC_DB_ENGINE_ERROR,
        level=ErrorLevel.ERROR,
        extra={"engine": "postgres"},
    )
    assert error.extra["engine"] == "postgres"
    assert "issue_codes" in error.extra


def test_superset_error_to_dict_with_extra():
    error = SupersetError(
        message="Something failed",
        error_type=SupersetErrorType.GENERIC_BACKEND_ERROR,
        level=ErrorLevel.ERROR,
        extra={"detail": "more info"},
    )
    d = error.to_dict()
    assert d["message"] == "Something failed"
    assert d["error_type"] == SupersetErrorType.GENERIC_BACKEND_ERROR
    assert d["extra"]["detail"] == "more info"


def test_superset_error_to_dict_without_extra():
    error = SupersetError(
        message="No extra",
        error_type=SupersetErrorType.FRONTEND_CSRF_ERROR,
        level=ErrorLevel.INFO,
    )
    d = error.to_dict()
    assert d["message"] == "No extra"
    assert "extra" not in d


def test_superset_error_issue_code_message_format():
    error = SupersetError(
        message="test",
        error_type=SupersetErrorType.COLUMN_DOES_NOT_EXIST_ERROR,
        level=ErrorLevel.ERROR,
    )
    for ic in error.extra["issue_codes"]:
        assert ic["message"].startswith(f"Issue {ic['code']} - ")
