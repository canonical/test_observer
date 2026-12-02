# Copyright 2026 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License version 3, as
# published by the Free Software Foundation.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
# You should have received a copy of the License along with this program.
# If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from test_observer.common.config import MAX_LISTING_PAGE_LIMIT
from test_observer.common.enums import Permission
from test_observer.data_access.audit import set_audit_context
from test_observer.data_access.models import (
    Artefact,
    ArtefactBuildEnvironmentReview,
    Base,
    ChangeAuthor,
)
from test_observer.data_access.models_enums import ArtefactStatus
from tests.conftest import override_permissions
from tests.data_generator import DataGenerator


@pytest.fixture(params=["artefacts", "environment-reviews"])
def audit_source(
    request: pytest.FixtureRequest,
    generator: DataGenerator,
) -> tuple[str, Artefact | ArtefactBuildEnvironmentReview]:
    if request.param == "artefacts":
        source = generator.gen_artefact()
    else:
        artefact = generator.gen_artefact()
        build = generator.gen_artefact_build(artefact)
        environment = generator.gen_environment()
        source = generator.gen_artefact_build_environment_review(build, environment)

    return f"/v1/audit/{request.param}/{source.id}", source


def _update_source(source: Artefact | ArtefactBuildEnvironmentReview) -> None:
    if isinstance(source, Artefact):
        source.comment = "updated"
    else:
        source.review_comment = "updated"


def _permission_for_source(source: Artefact | ArtefactBuildEnvironmentReview) -> Permission:
    if isinstance(source, Artefact):
        return Permission.view_artefact
    return Permission.view_environment_review


def test_decision_author_tracks_status_transitions_not_later_edits(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact()
    alice = generator.gen_user(name="Alice", email="alice@example.com")
    bob = generator.gen_user(name="Bob", email="bob@example.com")
    endpoint = f"/v1/audit/artefacts/{artefact.id}"

    assert test_client.get(endpoint).status_code == 403
    with override_permissions(Permission.view_artefact):
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": None, "name": None}

        set_audit_context(generator.db_session, user_id=alice.id)
        artefact.status = ArtefactStatus.APPROVED
        generator.db_session.flush()
        set_audit_context(generator.db_session, user_id=bob.id)
        artefact.comment = "unrelated edit"
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": "user", "name": "Alice"}
        for offset in (0, 1, 2, 100):
            page = test_client.get(endpoint, params={"limit": 1, "offset": offset}).json()
            assert page["decision_author"] == {"kind": "user", "name": "Alice"}

        artefact.status = ArtefactStatus.MARKED_AS_FAILED
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": "user", "name": "Bob"}

        artefact.status = ArtefactStatus.UNDECIDED
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": None, "name": None}
        set_audit_context(generator.db_session, user_id=alice.id)
        artefact.status = ArtefactStatus.MARKED_AS_FAILED
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": "user", "name": "Alice"}
        set_audit_context(generator.db_session, user_id=bob.id)
        artefact.status = ArtefactStatus.APPROVED
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": "user", "name": "Bob"}


def test_decision_author_handles_missing_history_and_automation(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact(status=ArtefactStatus.APPROVED)
    endpoint = f"/v1/audit/artefacts/{artefact.id}"
    with override_permissions(Permission.view_artefact):
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": "automation", "name": "tests"}

        audit_table = Base.metadata.tables["artefact_audit"]
        generator.db_session.execute(delete(audit_table).where(audit_table.c.id == artefact.id))
        artefact.comment = "first audited change to a previously approved artefact"
        generator.db_session.flush()
        assert test_client.get(endpoint).json()["decision_author"] == {"kind": None, "name": None}


def test_decision_author_identifies_application(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact()
    application = generator.gen_application(name="Release bot")
    set_audit_context(generator.db_session, application_id=application.id)
    artefact.status = ArtefactStatus.APPROVED
    generator.db_session.flush()

    with override_permissions(Permission.view_artefact):
        response = test_client.get(f"/v1/audit/artefacts/{artefact.id}")
    assert response.json()["decision_author"] == {"kind": "application", "name": "Release bot"}


def test_environment_review_history_does_not_lookup_decision_author(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact()
    build = generator.gen_artefact_build(artefact)
    review = generator.gen_artefact_build_environment_review(build, generator.gen_environment())
    with (
        override_permissions(Permission.view_environment_review),
        patch("test_observer.controllers.audit.audit._get_artefact_decision_author") as lookup,
    ):
        response = test_client.get(f"/v1/audit/environment-reviews/{review.id}")
    assert response.status_code == 200
    assert set(response.json()) == {"entries", "count", "limit", "offset"}
    lookup.assert_not_called()


def test_list_audit_history(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    _update_source(source)
    generator.db_session.commit()

    permission = _permission_for_source(source)
    response = test_client.get(endpoint)
    assert response.status_code == 403
    with override_permissions(permission):
        response = test_client.get(endpoint)

    assert response.status_code == 200
    payload = response.json()
    entries = payload["entries"]
    assert len(entries) == 2
    assert payload["count"] == 2
    assert payload["limit"] == 50
    assert payload["offset"] == 0
    expected_keys = {"entries", "count", "limit", "offset"}
    if isinstance(source, Artefact):
        expected_keys.add("decision_author")
    assert set(payload) == expected_keys
    assert all(set(entry) == {"id", "created_at", "author", "operation"} for entry in entries)
    assert {entry["operation"] for entry in entries} == {"I", "U"}
    assert all(
        entry["author"]
        == {"user_id": None, "application_id": None, "automation_name": "tests", "kind": "automation", "name": "tests"}
        for entry in entries
    )
    assert [(entry["created_at"], entry["id"]) for entry in entries] == sorted(
        ((entry["created_at"], entry["id"]) for entry in entries), reverse=True
    )


def test_list_audit_history_paginates_and_returns_total_count(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    _update_source(source)
    generator.db_session.commit()
    permission = _permission_for_source(source)

    with override_permissions(permission):
        complete = test_client.get(endpoint).json()
        page = test_client.get(endpoint, params={"limit": 1, "offset": 1}).json()
        past_end = test_client.get(endpoint, params={"limit": 1, "offset": 2}).json()

    extra = {"decision_author": complete["decision_author"]} if isinstance(source, Artefact) else {}
    assert page == {
        "entries": complete["entries"][1:2],
        "count": complete["count"],
        "limit": 1,
        "offset": 1,
        **extra,
    }
    assert past_end == {"entries": [], "count": complete["count"], "limit": 1, "offset": 2, **extra}


def test_list_audit_history_default_page_is_bounded(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    for index in range(51):
        if isinstance(source, Artefact):
            source.comment = f"update {index}"
        else:
            source.review_comment = f"update {index}"
        generator.db_session.flush()
    generator.db_session.commit()

    with override_permissions(_permission_for_source(source)):
        payload = test_client.get(endpoint).json()

    assert payload["limit"] == 50
    assert payload["offset"] == 0
    assert len(payload["entries"]) == 50
    assert payload["count"] == 52


def test_list_audit_history_orders_tied_timestamps_by_audit_id(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    _update_source(source)
    generator.db_session.commit()
    table_name = "artefact_audit" if isinstance(source, Artefact) else "artefact_build_environment_review_audit"
    audit_table = Base.metadata.tables[table_name]
    generator.db_session.execute(
        update(audit_table)
        .where(audit_table.c.id == source.id)
        .values(audit_timestamp=datetime(2026, 1, 1, tzinfo=UTC))
    )
    generator.db_session.commit()

    with override_permissions(_permission_for_source(source)):
        entries = test_client.get(endpoint).json()["entries"]

    ids = [entry["id"] for entry in entries]
    assert ids == sorted(ids, reverse=True)


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": MAX_LISTING_PAGE_LIMIT + 1},
        {"offset": -1},
    ],
)
def test_list_audit_history_rejects_invalid_pagination(
    test_client: TestClient,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
    params: dict[str, int],
):
    endpoint, source = audit_source
    with override_permissions(_permission_for_source(source)):
        response = test_client.get(endpoint, params=params)

    assert response.status_code == 422


def test_audit_detail_returns_typed_metadata_and_source_snapshot(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    generator.db_session.flush()
    permission = _permission_for_source(source)
    with override_permissions(permission):
        entries = test_client.get(endpoint).json()["entries"]
        response = test_client.get(f"{endpoint}/{entries[0]['id']}")

    assert response.status_code == 200
    detail = response.json()
    assert set(detail) == {"id", "operation", "created_at", "author", "data"}
    assert detail["id"] == entries[0]["id"]
    assert detail["operation"] == "I"
    assert detail["created_at"] == entries[0]["created_at"]
    assert detail["author"] == entries[0]["author"]
    assert detail["data"]["id"] == source.id
    assert set(detail["data"]) == set(source.__table__.columns.keys())
    assert "audit_pk" not in detail["data"]
    assert "audit_author_id" not in detail["data"]
    if isinstance(source, Artefact):
        assert detail["data"]["comment"] == source.comment
    else:
        assert detail["data"]["review_comment"] == source.review_comment


def test_list_audit_history_is_empty_when_no_audit_exists(
    test_client: TestClient,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    missing_endpoint = f"{endpoint.rsplit('/', 1)[0]}/999999999"
    permission = _permission_for_source(source)
    with override_permissions(permission):
        response = test_client.get(missing_endpoint)

    assert response.status_code == 200
    extra = {"decision_author": {"kind": None, "name": None}} if isinstance(source, Artefact) else {}
    assert response.json() == {"entries": [], "count": 0, "limit": 50, "offset": 0, **extra}


def test_audit_detail_requires_a_matching_parent(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    generator.db_session.flush()
    if isinstance(source, Artefact):
        other_endpoint = f"/v1/audit/artefacts/{generator.gen_artefact(name='other').id}"
    else:
        other_endpoint = _other_review_endpoint(generator, source)
    permission = _permission_for_source(source)
    with override_permissions(permission):
        audit_id = test_client.get(endpoint).json()["entries"][0]["id"]
        mismatched = test_client.get(f"{other_endpoint}/{audit_id}")
        missing = test_client.get(f"{endpoint}/999999999")

    assert mismatched.status_code == 404
    assert missing.status_code == 404


def _other_review_endpoint(
    generator: DataGenerator,
    source: ArtefactBuildEnvironmentReview,
) -> str:
    other_artefact = generator.gen_artefact(name="other")
    other_build = generator.gen_artefact_build(other_artefact)
    other_environment = generator.gen_environment(name="other")
    other_review = generator.gen_artefact_build_environment_review(other_build, other_environment)
    assert other_review.id != source.id
    return f"/v1/audit/environment-reviews/{other_review.id}"


def test_audit_history_remains_readable_after_source_deletion(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    generator.db_session.flush()
    permission = _permission_for_source(source)
    with override_permissions(permission):
        audit_id = test_client.get(endpoint).json()["entries"][0]["id"]

    db_session.delete(source)
    db_session.commit()

    with override_permissions(permission):
        entries = test_client.get(endpoint)
        detail = test_client.get(f"{endpoint}/{audit_id}")
        delete_detail = test_client.get(f"{endpoint}/{entries.json()['entries'][0]['id']}")

    assert entries.status_code == 200
    assert entries.json()["count"] == 2
    assert len(entries.json()["entries"]) == 2
    assert entries.json()["entries"][0]["operation"] == "D"
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == source.id
    assert delete_detail.status_code == 200
    assert delete_detail.json()["operation"] == "D"


@pytest.mark.parametrize("kind", ["user", "application", "unknown", "missing_user"])
def test_author_resolution(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
    kind: str,
):
    endpoint, source = audit_source
    expected: tuple[str | None, str | None]
    if kind == "user":
        actor = generator.gen_user(name="Alice", email="alice-audit@example.com")
        author = ChangeAuthor(user_id=actor.id)
        expected = ("user", "Alice")
    elif kind == "application":
        application = generator.gen_application(name="Audit client")
        author = ChangeAuthor(application_id=application.id)
        expected = ("application", "Audit client")
    elif kind == "missing_user":
        author = ChangeAuthor(user_id=999999999)
        expected = ("user", None)
    else:
        author = (
            generator.db_session.query(ChangeAuthor)
            .filter_by(user_id=None, application_id=None, automation_name=None)
            .one()
        )
        expected = (None, None)
    generator.db_session.add(author)
    generator.db_session.flush()
    table = Base.metadata.tables[
        "artefact_audit" if isinstance(source, Artefact) else "artefact_build_environment_review_audit"
    ]
    generator.db_session.execute(update(table).where(table.c.id == source.id).values(audit_author_id=author.id))
    generator.db_session.commit()
    with override_permissions(_permission_for_source(source)):
        entry = test_client.get(endpoint).json()["entries"][0]
        detail = test_client.get(f"{endpoint}/{entry['id']}").json()
    assert (entry["author"]["kind"], entry["author"]["name"]) == expected
    assert detail["author"] == entry["author"]


def test_list_and_detail_require_the_matching_view_permission(
    test_client: TestClient,
    generator: DataGenerator,
    audit_source: tuple[str, Artefact | ArtefactBuildEnvironmentReview],
):
    endpoint, source = audit_source
    generator.db_session.flush()
    permission = _permission_for_source(source)
    wrong_permission = (
        Permission.view_environment_review if permission == Permission.view_artefact else Permission.view_artefact
    )
    with override_permissions(permission):
        audit_id = test_client.get(endpoint).json()["entries"][0]["id"]

    with override_permissions(wrong_permission):
        assert test_client.get(endpoint).status_code == 403
        assert test_client.get(f"{endpoint}/{audit_id}").status_code == 403
