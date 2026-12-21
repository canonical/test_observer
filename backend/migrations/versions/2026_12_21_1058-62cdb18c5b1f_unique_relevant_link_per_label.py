# Copyright 2026 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License version 3, as
# published by the Free Software Foundation.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

"""Make (test_execution_id, label) unique on test_execution_relevant_link

Revision ID: 62cdb18c5b1f
Revises: f60c48110ab2
Create Date: 2026-12-21 10:58:00.000000+00:00

"""

from alembic import op

revision = "62cdb18c5b1f"
down_revision = "f60c48110ab2"
branch_labels = None
depends_on = None

CONSTRAINT = "test_execution_relevant_link_test_execution_id_label_key"


def upgrade() -> None:
    # Block writes while deduplicating and indexing, so that no new duplicates slip in.
    op.execute("LOCK TABLE test_execution_relevant_link IN SHARE ROW EXCLUSIVE MODE")

    # Keep the newest row (by created_at, then id) of each duplicated group.
    op.execute(
        """
        DELETE FROM test_execution_relevant_link
        WHERE id IN (
            SELECT id
            FROM (
                SELECT
                    id,
                    first_value(id) OVER (
                        PARTITION BY test_execution_id, label ORDER BY created_at DESC, id DESC
                    ) AS keep_id
                FROM test_execution_relevant_link
            ) AS ranked
            WHERE id <> keep_id
        )
        """
    )

    # Build the index under the SHARE lock (reads continue), then attach it as
    # the constraint, which only needs a brief ACCESS EXCLUSIVE lock.
    op.create_index(CONSTRAINT, "test_execution_relevant_link", ["test_execution_id", "label"], unique=True)
    op.execute(f"ALTER TABLE test_execution_relevant_link ADD CONSTRAINT {CONSTRAINT} UNIQUE USING INDEX {CONSTRAINT}")


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "test_execution_relevant_link", type_="unique")
