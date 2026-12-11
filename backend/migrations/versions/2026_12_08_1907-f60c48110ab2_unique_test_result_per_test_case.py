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

"""Make (test_execution_id, test_case_id) unique on test_result

Revision ID: f60c48110ab2
Revises: c39a5eedb008
Create Date: 2026-12-08 19:07:00.000000+00:00

"""

from alembic import op

revision = "f60c48110ab2"
down_revision = "c39a5eedb008"
branch_labels = None
depends_on = None

CONSTRAINT = "test_result_test_execution_id_test_case_id_key"


def upgrade() -> None:
    # CREATE INDEX CONCURRENTLY does not work through alembic's autocommit_block
    # with the pg8000 driver, so do it all in one transaction. Blocking writes
    # while deduplicating and indexing keeps new duplicates from slipping in.
    # Attachments are locked too, so none can be added to a row about to be deleted.
    op.execute("LOCK TABLE test_result, issue_test_result_attachment IN SHARE ROW EXCLUSIVE MODE")

    # Keep the newest row (by created_at, then id) of each duplicated group. Issue attachments of the
    # older rows move to it, unless it already has an attachment to that issue.
    op.execute(
        """
        CREATE TEMPORARY TABLE test_result_duplicate ON COMMIT DROP AS
        SELECT id AS old_id, keep_id
        FROM (
            SELECT
                id,
                first_value(id) OVER (
                    PARTITION BY test_execution_id, test_case_id ORDER BY created_at DESC, id DESC
                ) AS keep_id
            FROM test_result
        ) AS ranked
        WHERE id <> keep_id
        """
    )
    op.execute(
        """
        UPDATE issue_test_result_attachment AS attachment
        SET test_result_id = duplicate.keep_id
        FROM test_result_duplicate AS duplicate
        WHERE attachment.test_result_id = duplicate.old_id
        AND attachment.id IN (
            SELECT DISTINCT ON (d.keep_id, a.issue_id) a.id
            FROM issue_test_result_attachment AS a
            JOIN test_result_duplicate AS d ON a.test_result_id = d.old_id
            WHERE NOT EXISTS (
                SELECT 1 FROM issue_test_result_attachment AS kept
                WHERE kept.test_result_id = d.keep_id AND kept.issue_id = a.issue_id
            )
            ORDER BY d.keep_id, a.issue_id, a.id
        )
        """
    )
    op.execute("DELETE FROM test_result WHERE id IN (SELECT old_id FROM test_result_duplicate)")

    # Build the index under the SHARE lock (reads continue), then attach it as
    # the constraint, which only needs a brief ACCESS EXCLUSIVE lock.
    op.create_index(CONSTRAINT, "test_result", ["test_execution_id", "test_case_id"], unique=True)
    op.execute(f"ALTER TABLE test_result ADD CONSTRAINT {CONSTRAINT} UNIQUE USING INDEX {CONSTRAINT}")


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "test_result", type_="unique")
