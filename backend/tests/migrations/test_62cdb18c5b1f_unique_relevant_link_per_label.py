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

PREVIOUS_REV = "f60c48110ab2"
TARGET_REV = "62cdb18c5b1f"
CONSTRAINT = "test_execution_relevant_link_test_execution_id_label_key"


@pytest.fixture
def migration_context(db_url: str) -> Generator[tuple[Engine, Config], None, None]:
    url = make_url(db_url).set(database=f"test_unique_relevant_link_{uuid4().hex}")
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


def _insert_link(connection: Connection, id: int, execution: int, label: str, url: str, age_days: int = 0) -> None:
    connection.execute(
        text(
            """
            INSERT INTO test_execution_relevant_link
                (id, test_execution_id, label, url, created_at, updated_at)
            VALUES (:id, :execution, :label, :url, now() - :age * interval '1 day', now())
            """
        ),
        {"id": id, "execution": execution, "label": label, "url": url, "age": age_days},
    )


def _constraint_exists(engine: Engine) -> bool:
    with engine.connect() as connection:
        return bool(
            connection.scalar(text("SELECT count(*) FROM pg_constraint WHERE conname = :name"), {"name": CONSTRAINT})
        )


def test_keeps_newest_duplicate_and_adds_constraint(migration_context: tuple[Engine, Config]) -> None:
    engine, config = migration_context
    with engine.begin() as connection:
        # The parent rows are irrelevant here, so skip the foreign key checks
        connection.execute(text("SET session_replication_role = replica"))
        _insert_link(connection, 1, 1, "Logs", "https://example.com/logs/1")
        _insert_link(connection, 2, 1, "Logs", "https://example.com/logs/1")
        _insert_link(connection, 3, 1, "Logs", "https://example.com/logs/2")
        _insert_link(connection, 4, 1, "Report", "https://example.com/logs/1")
        # The newest is decided by created_at first: id 6 is the higher id but the older row
        _insert_link(connection, 5, 2, "Logs", "https://example.com/logs/3")
        _insert_link(connection, 6, 2, "Logs", "https://example.com/logs/4", age_days=1)

    command.upgrade(config, TARGET_REV)

    with engine.connect() as connection:
        kept = connection.scalars(text("SELECT id FROM test_execution_relevant_link ORDER BY id"))
        assert list(kept) == [3, 4, 5]
    assert _constraint_exists(engine)

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("SET session_replication_role = replica"))
        _insert_link(connection, 7, 1, "Logs", "https://example.com/logs/5")


def test_downgrade_drops_the_constraint(migration_context: tuple[Engine, Config]) -> None:
    engine, config = migration_context
    command.upgrade(config, TARGET_REV)
    assert _constraint_exists(engine)

    command.downgrade(config, PREVIOUS_REV)
    assert not _constraint_exists(engine)

    command.upgrade(config, TARGET_REV)
    assert _constraint_exists(engine)
