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
"""Persistence for Devin agent chat sessions."""

from __future__ import annotations

import uuid
from typing import Any

from flask_appbuilder import Model
from sqlalchemy import Column, String, Text
from sqlalchemy_utils import UUIDType

from superset.models.helpers import AuditMixinNullable
from superset.utils import json


class DevinChat(Model, AuditMixinNullable):
    """A saved Devin chat: the streamed transcript plus its created artifacts.

    The transcript (``data``) holds the frontend ``Turn[]`` verbatim. Charts and
    dashboards are referenced by URL inside it; they are real Superset objects, so
    reloading a chat re-renders them by pointing at the live resources.
    """

    __tablename__ = "devin_chat"

    uuid = Column(UUIDType(binary=True), default=uuid.uuid4, primary_key=True)
    title = Column(String(255))
    data = Column(Text)  # JSON-encoded list of transcript turns

    @property
    def turns(self) -> list[dict[str, Any]]:
        return json.loads(self.data) if self.data else []

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.uuid.hex,
            "title": self.title,
            "turns": self.turns,
            "changed_on": self.changed_on.isoformat() if self.changed_on else None,
        }

    def to_summary(self) -> dict[str, Any]:
        return {
            "id": self.uuid.hex,
            "title": self.title,
            "changed_on": self.changed_on.isoformat() if self.changed_on else None,
        }
