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

from collections.abc import Generator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy_utils import create_database, drop_database  # type: ignore[import-untyped]

from tests.data_generator import DataGenerator

PREVIOUS_REV = "c39a5eedb008"
TARGET_REV = "e0dd343b594a"


@pytest.fixture
def migration_context(db_url: str) -> Generator[tuple[Engine, Config], None, None]:
    url = make_url(db_url).set(database=f"test_scope_test_cases_{uuid4().hex}")
    create_database(url)
    engine = create_engine(url)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
    try:
        command.upgrade(config, PREVIOUS_REV)
        yield engine, config
    finally:
        engine.dispose()
        drop_database(url)


def _insert_test_case(session: Session, name: str, template_id: str) -> int:
    return session.execute(
        text(
            """
            INSERT INTO test_case (name, category, template_id, created_at, updated_at)
            VALUES (:name, 'category', :template_id, NOW(), NOW())
            RETURNING id
            """
        ),
        {"name": name, "template_id": template_id},
    ).scalar_one()


def _insert_test_result(session: Session, test_case_id: int, test_execution_id: int) -> None:
    session.execute(
        text(
            """
            INSERT INTO test_result (status, comment, io_log, test_case_id, test_execution_id, created_at, updated_at)
            VALUES ('PASSED', '', '', :test_case_id, :test_execution_id, NOW(), NOW())
            """
        ),
        {"test_case_id": test_case_id, "test_execution_id": test_execution_id},
    )


def test_splits_shared_test_case_names_by_family(
    migration_context: tuple[Engine, Config],
) -> None:
    engine, config = migration_context
    name = "shared-test-case"

    with sessionmaker(bind=engine)() as session:
        generator = DataGenerator(session)
        execution_ids = {}
        for family in ("snap", "deb"):
            artefact = generator.gen_artefact("beta", family=family, name=f"{family}-artefact")
            artefact_build = generator.gen_artefact_build(artefact)
            environment = generator.gen_environment(name=f"{family}-environment")
            execution_ids[family] = generator.gen_test_execution(artefact_build, environment).id
        session.commit()

        test_case_id = _insert_test_case(session, name, "stale-template")
        orphan_id = _insert_test_case(session, "orphan-test-case", "orphan-template")
        for execution_id in execution_ids.values():
            _insert_test_result(session, test_case_id, execution_id)
        session.commit()

    command.upgrade(config, TARGET_REV)

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT tc.family, tc.template_id, tr.test_execution_id
                FROM test_case tc
                JOIN test_result tr ON tr.test_case_id = tc.id
                WHERE tc.name = :name
                ORDER BY tc.family
                """
            ),
            {"name": name},
        ).all()
        assert [(family, template_id, execution_id) for family, template_id, execution_id in rows] == [
            ("deb", "stale-template", execution_ids["deb"]),
            ("snap", "stale-template", execution_ids["snap"]),
        ]

        assert (
            connection.scalar(
                text("SELECT family FROM test_case WHERE id = :id"),
                {"id": orphan_id},
            )
            is None
        )

        # Older API instances do not write family during a rolling upgrade.
        connection.execute(
            text(
                """
                INSERT INTO test_case (name, category, template_id, created_at, updated_at)
                VALUES ('legacy-test-case', 'category', '', NOW(), NOW())
                """
            )
        )

        # Legacy writes stay unique by name while old instances are around.
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                text(
                    """
                    INSERT INTO test_case (name, category, template_id, created_at, updated_at)
                    VALUES ('legacy-test-case', 'category', '', NOW(), NOW())
                    """
                )
            )

        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                text(
                    """
                    INSERT INTO test_case (name, family, category, template_id, created_at, updated_at)
                    VALUES (:name, 'snap', 'category', '', NOW(), NOW())
                    """
                ),
                {"name": name},
            )

        connection.execute(
            text(
                """
                INSERT INTO test_case (name, family, category, template_id, created_at, updated_at)
                VALUES (:name, 'image', 'category', '', NOW(), NOW())
                """
            ),
            {"name": name},
        )
        connection.rollback()

    command.downgrade(config, PREVIOUS_REV)

    with engine.connect() as connection:
        remaining = connection.execute(
            text("SELECT id, template_id FROM test_case WHERE name = :name"),
            {"name": name},
        ).all()
        assert len(remaining) == 1
        assert remaining[0].template_id == "stale-template"
        assert set(
            connection.scalars(
                text(
                    """
                    SELECT tr.test_execution_id
                    FROM test_result tr
                    JOIN test_case tc ON tc.id = tr.test_case_id
                    WHERE tc.name = :name
                    """
                ),
                {"name": name},
            )
        ) == {execution_ids["snap"], execution_ids["deb"]}
