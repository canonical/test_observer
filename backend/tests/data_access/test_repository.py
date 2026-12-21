# Copyright 2023 Canonical Ltd.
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
# SPDX-FileCopyrightText: Copyright 2023 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

"""Test services functions"""

import threading
from collections.abc import Sequence
from typing import TypeVar

import pytest
from pydantic import HttpUrl
from pytest import MonkeyPatch
from sqlalchemy import Engine, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Query, Session, sessionmaker

from test_observer.controllers.families.validation import map_family_fk_violation
from test_observer.data_access.errors import postgres_error_details
from test_observer.data_access.models import (
    Artefact,
    ArtefactBuild,
    ArtefactMatchingRule,
    Environment,
    TestCase,
    TestExecution,
    TestExecutionRelevantLink,
)
from test_observer.data_access.repository import (
    create_test_execution_relevant_link,
    get_or_create,
    get_or_create_environments,
)
from tests.data_generator import DataGenerator

_T = TypeVar("_T")


def test_create_test_execution_relevant_link(db_session: Session, generator: DataGenerator):
    """Test creating a relevant link for a test execution."""
    # Arrange
    artefact = generator.gen_artefact()
    artefact_build = generator.gen_artefact_build(artefact=artefact)
    environment = generator.gen_environment()

    test_execution = generator.gen_test_execution(artefact_build=artefact_build, environment=environment)

    label = "Test Link"
    url = HttpUrl("https://example.com/test-link")

    # Act
    link = create_test_execution_relevant_link(db_session, test_execution.id, label, url)

    # Assert
    assert link.label == label
    assert HttpUrl(link.url) == url
    assert link.test_execution_id == test_execution.id
    assert link.created_at is not None
    db_session.refresh(test_execution)
    assert any(rl.id == link.id for rl in test_execution.relevant_links)


def test_create_test_execution_relevant_link_concurrent_same_label(db_engine: Engine):
    """Concurrent creates for the same (execution, label) must not raise IntegrityError."""
    # Use sessions bound directly to the engine (not the transactional db_session
    # fixture) so the execution is committed and visible to the worker threads.
    for iteration in range(3):
        setup_session = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)()
        try:
            generator = DataGenerator(setup_session)
            artefact = generator.gen_artefact(name=f"concurrent-link-{iteration}")
            artefact_build = generator.gen_artefact_build(artefact=artefact)
            environment = generator.gen_environment(name=f"concurrent-link-{iteration}")
            test_execution = generator.gen_test_execution(artefact_build=artefact_build, environment=environment)
            test_execution_id, artefact_build_id, artefact_id, environment_id = (
                test_execution.id,
                artefact_build.id,
                artefact.id,
                environment.id,
            )
        finally:
            setup_session.close()

        barrier = threading.Barrier(2)
        results: list[tuple[int, str]] = []
        errors: list[Exception] = []

        def create_link(
            url: str,
            barrier: threading.Barrier = barrier,
            test_execution_id: int = test_execution_id,
            results: list[tuple[int, str]] = results,
            errors: list[Exception] = errors,
        ) -> None:
            session = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)()
            try:
                barrier.wait(timeout=10)
                link = create_test_execution_relevant_link(session, test_execution_id, "Logs", HttpUrl(url))
                results.append((link.id, str(link.url)))
            except Exception as exc:  # noqa: BLE001 - surfaced via assertion below
                errors.append(exc)
            finally:
                session.close()

        links: Sequence[TestExecutionRelevantLink] = []
        try:
            threads = [
                threading.Thread(target=create_link, args=(url,))
                for url in ("https://example.com/logs/1", "https://example.com/logs/2")
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)

            verify_session = sessionmaker(bind=db_engine)()
            try:
                links = verify_session.scalars(
                    select(TestExecutionRelevantLink).where(
                        TestExecutionRelevantLink.test_execution_id == test_execution_id,
                        TestExecutionRelevantLink.label == "Logs",
                    )
                ).all()
            finally:
                verify_session.close()
        finally:
            # Clean up the committed rows so later tests see an empty database.
            cleanup_session = sessionmaker(bind=db_engine)()
            try:
                for model, row_id in (
                    (TestExecution, test_execution_id),
                    (ArtefactBuild, artefact_build_id),
                    (Artefact, artefact_id),
                    (Environment, environment_id),
                ):
                    row = cleanup_session.get(model, row_id)
                    if row is not None:
                        cleanup_session.delete(row)
                cleanup_session.commit()
            finally:
                cleanup_session.close()

        assert not errors
        assert len(results) == 2
        assert len({link_id for link_id, _url in results}) == 1
        assert len(links) == 1
        assert links[0].url in {"https://example.com/logs/1", "https://example.com/logs/2"}


def test_get_or_create_returns_existing(db_session: Session):
    """Test that get_or_create returns an existing instance if it exists."""

    # Arrange
    test_case = TestCase(name="existing", category="category")
    db_session.add(test_case)
    db_session.commit()

    # Act
    result = get_or_create(
        db_session,
        model=type(test_case),
        filter_kwargs={
            "name": test_case.name,
            "category": test_case.category,
        },
    )

    assert test_case.id == result.id


def test_get_or_create_creates_new(db_session: Session):
    """Test that get_or_create creates a new instance if it doesn't exist."""

    # Arrange
    test_case = TestCase(name="new", category="category")

    # Act

    # Because of the way get_or_create attempts to create an instance,
    # we must make sure every required field of the model is included
    # in one of filter_kwargs or creation_kwargs
    # for the case when the model doesn't exist
    result = get_or_create(
        db_session,
        model=type(test_case),
        filter_kwargs={"name": test_case.name, "category": test_case.category},
    )

    assert result.id is not None
    assert result.name == test_case.name


def test_get_or_create_race_condition(
    db_session: Session,
    monkeypatch: MonkeyPatch,
):
    """
    Test that get_or_create handles a race condition,
    where another process creates the instance after we check for its existence
    but before we try to create it.
    """

    # Arrange

    # get_or_create calls query.first() to check if the instance exists,
    # so we mock the first() method to return None,
    # as if the instance did not exist
    def mock_first(_: Query[_T]) -> None:
        return None

    monkeypatch.setattr(Query, "first", mock_first)

    # We add the instance to the database to simulate another process creating it
    test_case = TestCase(name="new", category="category")
    db_session.add(test_case)
    db_session.commit()

    # We want to check that we raise the IntegrityError by checking calls to `one()`,
    # which only happens in the exception handling
    calls = {"one": 0}
    one = Query.one

    def mock_one(self: Query[_T]) -> _T:
        calls["one"] += 1
        return one(self)

    monkeypatch.setattr(Query, "one", mock_one)

    # Act

    # Because of the way get_or_create attempts to create an instance,
    # we must make sure every required field of the model is included
    # in one of filter_kwargs or creation_kwargs
    # for the case when the model doesn't exist
    result = get_or_create(
        db_session,
        model=type(test_case),
        filter_kwargs={"name": test_case.name, "category": test_case.category},
    )

    assert result.id == test_case.id
    assert calls["one"] == 1


def test_get_or_create_does_not_commit(
    db_session: Session,
):
    """Test that get_or_create does not commit the transaction."""

    # Arrange
    test_case_name = "new_uncommitted"
    test_case_category = "category"

    # Act - create instance using get_or_create
    result = get_or_create(
        db_session,
        model=TestCase,
        filter_kwargs={"name": test_case_name, "category": test_case_category},
    )

    # Assert - the instance should exist in the session
    assert result.id is not None
    assert result.name == test_case_name

    # But it should not be committed to the database
    # Rollback and verify the instance is gone
    db_session.rollback()

    # Query again - should not find the instance since it wasn't committed
    not_found = db_session.query(TestCase).filter_by(name=test_case_name, category=test_case_category).first()
    assert not_found is None


def test_get_or_create_propagates_unrelated_unique_violation(db_session: Session):
    db_session.add(TestCase(name="same", category="existing"))
    db_session.flush()

    with pytest.raises(IntegrityError) as error:
        get_or_create(db_session, TestCase, {"name": "same", "category": "different"})
    assert postgres_error_details(error.value) == ("23505", "test_case_name_key")
    assert db_session.query(TestCase).filter_by(name="same").one().category == "existing"


def test_get_or_create_propagates_unique_violation_from_pending_objects(db_session: Session, monkeypatch: MonkeyPatch):
    db_session.add_all([TestCase(name="target", category="cat"), TestCase(name="other", category="cat")])
    db_session.flush()
    db_session.add(TestCase(name="other", category="cat"))
    monkeypatch.setattr(Query, "first", lambda _: None)

    with pytest.raises(IntegrityError) as error:
        get_or_create(db_session, TestCase, {"name": "target", "category": "cat"})
    assert postgres_error_details(error.value) == ("23505", "test_case_name_key")


def test_get_or_create_propagates_foreign_key_violation(db_session: Session):
    with pytest.raises(DBAPIError) as error:
        get_or_create(db_session, ArtefactMatchingRule, {"family": "unregistered"})
    assert postgres_error_details(error.value) == ("23503", "artefact_matching_rule_family_fkey")
    assert db_session.query(ArtefactMatchingRule).count() == 0


def test_family_error_mapper_propagates_other_foreign_key(db_session: Session):
    with (
        pytest.raises(DBAPIError) as error,
        map_family_fk_violation(db_session, "artefact_family_fkey", "unregistered", ("body", "family")),
    ):
        db_session.add(ArtefactMatchingRule(family="unregistered"))
        db_session.flush()
    assert postgres_error_details(error.value) == ("23503", "artefact_matching_rule_family_fkey")
    assert db_session.query(ArtefactMatchingRule).count() == 0


def test_get_or_create_environments_empty_input(db_session: Session):
    assert get_or_create_environments(db_session, []) == []


def test_get_or_create_environments_bulk_create_and_reuse(db_session: Session):
    # Act: create first batch
    keys_1 = [("bulk_env_a", "amd64"), ("bulk_env_b", "arm64")]
    result_1 = get_or_create_environments(db_session, keys_1)

    assert len(result_1) == 2
    assert (result_1[0].name, result_1[0].architecture) == ("bulk_env_a", "amd64")
    assert (result_1[1].name, result_1[1].architecture) == ("bulk_env_b", "arm64")
    assert result_1[0].id is not None
    assert result_1[1].id is not None

    # Act: second batch has one existing, one new, plus duplicate in input
    keys_2 = [("bulk_env_a", "amd64"), ("bulk_env_c", "riscv64"), ("bulk_env_a", "amd64")]
    result_2 = get_or_create_environments(db_session, keys_2)

    assert len(result_2) == 2
    assert result_2[0].id == result_1[0].id
    assert (result_2[1].name, result_2[1].architecture) == ("bulk_env_c", "riscv64")
    assert result_2[1].id not in (result_1[0].id, result_1[1].id)
