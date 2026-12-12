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

"""Scope test cases by family

Test cases were keyed by name only, so a name shared by artefacts of different
families kept overwriting the template_id and category of the single row. Give
every test case a family and key it by (name, family) instead.

Existing rows are attributed to the families of the results that reference
them. A name that was used by several families is split into one test case per
family and the results are re-pointed at the matching row. Rows without any
results carry no family information and keep a NULL family.

This is the expand step of the change. ``family`` stays nullable so that old
API instances, which do not write the column yet, keep working during a rolling
upgrade. New writers claim a legacy NULL row instead of creating a sibling, and
a partial unique index keeps legacy NULL writes unique by name. A later contract
migration can backfill or remove the remaining NULL rows and enforce NOT NULL
once old writers are gone.

Revision ID: e0dd343b594a
Revises: c39a5eedb008
Create Date: 2026-12-09 15:30:00.000000+00:00

"""

import sqlalchemy as sa
from alembic import op

revision = "e0dd343b594a"
down_revision = "c39a5eedb008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The old unique constraint on name blocks inserting the per-family rows
    # for names that are shared between families.
    op.drop_constraint(op.f("test_case_name_key"), "test_case", type_="unique")
    op.add_column("test_case", sa.Column("family", sa.String(length=100), nullable=True))
    # Old API instances keep looking test cases up by name and insert them
    # without a family. Keep at most one such legacy row per name, so a new
    # writer can claim it instead of creating a sibling row for the same name.
    op.create_index(
        "idx_test_case_name_null_family",
        "test_case",
        ["name"],
        unique=True,
        postgresql_where=sa.text("family IS NULL"),
    )

    connection = op.get_bind()

    test_cases = (
        connection.execute(
            sa.text(
                """
                SELECT
                    tc.id,
                    tc.name,
                    tc.category,
                    tc.template_id,
                    array_agg(DISTINCT a.family ORDER BY a.family) AS families
                FROM test_case tc
                JOIN test_result tr ON tr.test_case_id = tc.id
                JOIN test_execution te ON te.id = tr.test_execution_id
                JOIN artefact_build ab ON ab.id = te.artefact_build_id
                JOIN artefact a ON a.id = ab.artefact_id
                GROUP BY tc.id
                """
            )
        )
        .mappings()
        .all()
    )

    for test_case in test_cases:
        keep_family, *other_families = test_case["families"]
        connection.execute(
            sa.text("UPDATE test_case SET family = :family WHERE id = :id"),
            {"family": keep_family, "id": test_case["id"]},
        )

        for family in other_families:
            new_id = connection.execute(
                sa.text(
                    """
                    INSERT INTO test_case (name, category, template_id, family, created_at, updated_at)
                    VALUES (:name, :category, :template_id, :family, NOW(), NOW())
                    RETURNING id
                    """
                ),
                {
                    "name": test_case["name"],
                    "category": test_case["category"],
                    "template_id": test_case["template_id"],
                    "family": family,
                },
            ).scalar_one()

            connection.execute(
                sa.text(
                    """
                    UPDATE test_result
                    SET test_case_id = :new_id
                    WHERE test_case_id = :old_id
                      AND test_execution_id IN (
                          SELECT te.id
                          FROM test_execution te
                          JOIN artefact_build ab ON ab.id = te.artefact_build_id
                          JOIN artefact a ON a.id = ab.artefact_id
                          WHERE a.family = :family
                      )
                    """
                ),
                {"new_id": new_id, "old_id": test_case["id"], "family": family},
            )

    # Rows with no results stay NULL: there is no family information to recover,
    # and guessing one would misclassify test cases from other families.
    op.create_foreign_key(
        op.f("test_case_family_fkey"),
        "test_case",
        "family",
        ["family"],
        ["name"],
    )
    op.create_index(op.f("test_case_family_ix"), "test_case", ["family"], unique=False)
    op.create_unique_constraint(op.f("test_case_name_family_key"), "test_case", ["name", "family"])


def downgrade() -> None:
    # Collapse the per-family rows back into one row per name, keeping the
    # lowest id and re-pointing the results of the rows that are removed.
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            UPDATE test_result
            SET test_case_id = keep.keep_id
            FROM test_case tc
            JOIN (
                SELECT name, MIN(id) AS keep_id
                FROM test_case
                GROUP BY name
            ) keep ON keep.name = tc.name
            WHERE test_result.test_case_id = tc.id
              AND tc.id <> keep.keep_id
            """
        )
    )
    connection.execute(
        sa.text(
            """
            DELETE FROM test_case tc
            USING (
                SELECT name, MIN(id) AS keep_id
                FROM test_case
                GROUP BY name
            ) keep
            WHERE tc.name = keep.name
              AND tc.id <> keep.keep_id
            """
        )
    )

    op.drop_constraint(op.f("test_case_name_family_key"), "test_case", type_="unique")
    op.drop_index(op.f("test_case_family_ix"), table_name="test_case")
    op.drop_index("idx_test_case_name_null_family", table_name="test_case")
    op.drop_constraint(op.f("test_case_family_fkey"), "test_case", type_="foreignkey")
    op.drop_column("test_case", "family")
    op.create_unique_constraint(op.f("test_case_name_key"), "test_case", ["name"])
