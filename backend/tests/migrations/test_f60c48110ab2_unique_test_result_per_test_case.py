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
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy_utils import create_database, drop_database  # type: ignore[import-untyped]

PREVIOUS_REV = "c39a5eedb008"
TARGET_REV = "f60c48110ab2"
CONSTRAINT = "test_result_test_execution_id_test_case_id_key"


@pytest.fixture
def migration_context(db_url: str) -> Generator[tuple[Engine, Config], None, None]:
    url = make_url(db_url).set(database=f"test_unique_test_result_{uuid4().hex}")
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


def _insert_result(connection: Connection, id: int, execution: int, case: int, age_days: int = 0) -> None:
    connection.execute(
        text(
            """
            INSERT INTO test_result
                (id, status, comment, io_log, test_execution_id, test_case_id, created_at, updated_at)
            VALUES (:id, 'PASSED', '', '', :execution, :case, now() - :age * interval '1 day', now())
            """
        ),
        {"id": id, "execution": execution, "case": case, "age": age_days},
    )


def _insert_attachment(connection: Connection, id: int, issue: int, result: int) -> None:
    connection.execute(
        text(
            """
            INSERT INTO issue_test_result_attachment (id, issue_id, test_result_id, created_at, updated_at)
            VALUES (:id, :issue, :result, now(), now())
            """
        ),
        {"id": id, "issue": issue, "result": result},
    )


def _constraint_exists(engine: Engine) -> bool:
    with engine.connect() as connection:
        return bool(
            connection.scalar(text("SELECT count(*) FROM pg_constraint WHERE conname = :name"), {"name": CONSTRAINT})
        )


def test_keeps_newest_duplicate_moves_attachments_and_adds_constraint(
    migration_context: tuple[Engine, Config],
) -> None:
    engine, config = migration_context
    with engine.begin() as connection:
        # The parent rows are irrelevant here, so skip the foreign key checks
        connection.execute(text("SET session_replication_role = replica"))
        for result_id, case in [(1, 10), (2, 10), (3, 10), (4, 11), (5, 12), (6, 12)]:
            _insert_result(connection, result_id, 1, case)
        # The newest is decided by created_at first: id 6 is the higher id but the older row
        connection.execute(text("UPDATE test_result SET created_at = now() - interval '1 day' WHERE id = 6"))
        _insert_result(connection, 7, 2, 10)
        # Issue 100 is on two older rows and 101 on the kept row: moved once,
        # and not moved when the kept row already has it.
        _insert_attachment(connection, 1, 100, 1)
        _insert_attachment(connection, 2, 100, 2)
        _insert_attachment(connection, 3, 101, 2)
        _insert_attachment(connection, 4, 101, 3)
        _insert_attachment(connection, 5, 102, 7)

    command.upgrade(config, TARGET_REV)

    with engine.connect() as connection:
        assert list(connection.scalars(text("SELECT id FROM test_result ORDER BY id"))) == [3, 4, 5, 7]
        attachments = connection.execute(
            text("SELECT issue_id, test_result_id FROM issue_test_result_attachment ORDER BY issue_id, test_result_id")
        ).all()
        assert [tuple(row) for row in attachments] == [(100, 3), (101, 3), (102, 7)]
    assert _constraint_exists(engine)

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("SET session_replication_role = replica"))
        _insert_result(connection, 8, 1, 10)


def test_downgrade_drops_the_constraint(migration_context: tuple[Engine, Config]) -> None:
    engine, config = migration_context
    command.upgrade(config, TARGET_REV)
    assert _constraint_exists(engine)

    command.downgrade(config, PREVIOUS_REV)
    assert not _constraint_exists(engine)

    command.upgrade(config, TARGET_REV)
    assert _constraint_exists(engine)
