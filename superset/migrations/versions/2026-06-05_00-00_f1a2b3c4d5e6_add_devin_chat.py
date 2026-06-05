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
"""add devin_chat

Revision ID: f1a2b3c4d5e6
Revises: 33d7e0e21daa
Create Date: 2026-06-05 00:00:00.000000

"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy_utils import UUIDType

from superset.migrations.shared.utils import create_table

# revision identifiers, used by Alembic.
revision = "f1a2b3c4d5e6"
down_revision = "33d7e0e21daa"


def upgrade():
    create_table(
        "devin_chat",
        sa.Column(
            "uuid", UUIDType(binary=True), primary_key=True, default=uuid4
        ),
        sa.Column("title", sa.String(255), nullable=True),
        sa.Column("data", sa.Text(), nullable=True),
        sa.Column("created_on", sa.DateTime(), nullable=True),
        sa.Column("changed_on", sa.DateTime(), nullable=True),
        sa.Column(
            "created_by_fk",
            sa.Integer(),
            sa.ForeignKey("ab_user.id"),
            nullable=True,
        ),
        sa.Column(
            "changed_by_fk",
            sa.Integer(),
            sa.ForeignKey("ab_user.id"),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_table("devin_chat")
