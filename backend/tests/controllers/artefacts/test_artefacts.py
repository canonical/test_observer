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

from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import partial
from operator import itemgetter
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Query, Session

from test_observer.common.enums import Permission
from test_observer.data_access.models import (
    Artefact,
    ArtefactBuild,
    ArtefactBuildEnvironmentReview,
    Environment,
    IssueTestResultAttachment,
    Notification,
    TestEvent,
    TestExecution,
    TestExecutionMetadata,
    TestExecutionRelevantLink,
    TestResult,
)
from test_observer.data_access.models import (
    TestPlan as ArtefactTestPlan,
)
from test_observer.data_access.models_enums import (
    ArtefactBuildEnvironmentReviewDecision,
    ArtefactStatus,
    NotificationType,
)
from test_observer.main import app
from test_observer.users.user_injection import get_current_user
from tests.conftest import authenticate_user, make_authenticated_request, override_permissions
from tests.data_generator import DataGenerator


@pytest.fixture
def artefact_request() -> dict[str, Any]:
    return {
        "family": "charm",
        "name": "postgresql",
        "version": "42",
        "track": "14",
        "branch": "",
        "stage": "edge",
    }


def test_create_empty_artefact(test_client: TestClient, db_session: Session, artefact_request: dict[str, Any]):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request), Permission.change_artefact
    )

    assert response.status_code == 200
    body = response.json()
    assert body.items() >= artefact_request.items()
    assert body["status"] == ArtefactStatus.UNDECIDED
    assert body["reviewers"] == []
    assert body["expected_environments"] == []
    assert body["all_environment_reviews_count"] == 0
    assert body["completed_environment_reviews_count"] == 0
    assert db_session.query(Artefact).count() == 1
    for model in (ArtefactBuild, TestExecution, TestResult, ArtefactTestPlan, Environment):
        assert db_session.query(model).count() == 0


def test_create_artefact_mirrors_flat_fields_in_attributes(test_client: TestClient, artefact_request: dict[str, Any]):
    request = artefact_request | {"store": "ubuntu", "attributes": {"client": "value", "track": "conflicting"}}

    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=request), Permission.change_artefact
    )

    assert response.status_code == 200
    assert response.json()["attributes"] == {"client": "value", "track": "14", "store": "ubuntu"}


def test_create_artefact_accepts_family_at_max_length(
    test_client: TestClient, generator: DataGenerator, artefact_request: dict[str, Any]
):
    family = "f" * 100
    generator.gen_family(family)

    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request | {"family": family}),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["family"] == family


@pytest.mark.parametrize(
    "fields,changes",
    [
        ({"family": "snap"}, {"store": "another-store"}),
        ({"family": "charm"}, {"store": "another-store"}),
        (
            {"family": "deb", "series": "noble", "repo": "main", "source": "postgresql"},
            {"track": "another-track", "branch": "another-branch"},
        ),
        (
            {"family": "image", "sha256": "abc123"},
            {"name": "another-name", "version": "another-version", "image_url": "https://example.com/image"},
        ),
        ({"family": "solution"}, {"track": "another-track", "branch": "another-branch"}),
    ],
)
def test_create_artefact_is_idempotent(
    test_client: TestClient, artefact_request: dict[str, Any], fields: dict, changes: dict
):
    request = artefact_request | fields
    with override_permissions(Permission.change_artefact):
        created = test_client.post("/v1/artefacts", json=request)
        repeated = test_client.post(
            "/v1/artefacts", json=request | changes | {"stage": "stable", "attributes": {"new": "value"}}
        )

    assert created.status_code == 200
    assert repeated.status_code == 200
    assert repeated.json() == created.json()


@pytest.mark.parametrize(
    "fields,changes",
    [
        ({}, {"name": "mysql"}),
        ({}, {"version": "43"}),
        ({}, {"track": "16"}),
        ({}, {"branch": "test-branch"}),
        ({}, {"family": "snap"}),
        ({"family": "snap"}, {"branch": "test-branch"}),
        ({"family": "deb"}, {"series": "noble"}),
        ({"family": "deb"}, {"repo": "universe"}),
        ({"family": "deb"}, {"source": "another-source"}),
        ({"family": "image", "sha256": "abc123"}, {"sha256": "def456"}),
        ({"family": "solution"}, {"version": "43"}),
    ],
)
def test_create_artefact_isolates_identity(
    test_client: TestClient, artefact_request: dict[str, Any], fields: dict, changes: dict
):
    request = artefact_request | fields
    with override_permissions(Permission.change_artefact):
        first = test_client.post("/v1/artefacts", json=request)
        second = test_client.post("/v1/artefacts", json=request | changes)

    assert first.status_code == second.status_code == 200
    assert first.json()["id"] != second.json()["id"]


@pytest.mark.parametrize("concurrent_insert", [False, True])
def test_create_artefact_preserves_existing(
    generator: DataGenerator,
    test_client: TestClient,
    artefact_request: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    concurrent_insert: bool,
):
    artefact = generator.gen_artefact(
        family="charm",
        name="postgresql",
        version="42",
        track="14",
        stage="stable",
        status=ArtefactStatus.APPROVED,
        archived=True,
        attributes={"existing": "value"},
    )
    updated_at = artefact.updated_at
    if concurrent_insert:
        # Simulate another request winning the insert after the initial lookup.
        monkeypatch.setattr(Query, "first", lambda _: None)

    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request), Permission.change_artefact
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == artefact.id
    assert body["stage"] == "stable"
    assert body["status"] == ArtefactStatus.APPROVED
    assert body["archived"] is True
    assert body["attributes"] == {"existing": "value"}
    assert artefact.updated_at == updated_at


@pytest.mark.parametrize("permissions", [[], [Permission.view_artefact], [Permission.change_test]])
def test_create_artefact_requires_change_permission(
    test_client: TestClient, artefact_request: dict[str, Any], permissions: list[Permission]
):
    with override_permissions(*permissions):
        response = test_client.post("/v1/artefacts", json=artefact_request)
    assert response.status_code == 403


@pytest.mark.parametrize(
    "changes",
    [
        {"family": "unknown"},
        {"family": "f" * 101},
        {"name": ""},
        {"name": "n" * 201},
        {"version": ""},
        {"stage": "s" * 101},
        {"stage": None},
        {"branch": "b" * 201},
        {"os": "o" * 201},
        {"release": "r" * 201},
    ],
)
def test_create_artefact_validates_input(
    test_client: TestClient, db_session: Session, artefact_request: dict[str, Any], changes: dict
):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request | changes), Permission.change_artefact
    )
    assert response.status_code == 422
    assert db_session.query(Artefact).count() == 0


def test_create_artefact_unknown_family_details(test_client: TestClient, artefact_request: dict[str, Any]):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request | {"family": "unregistered"}),
        Permission.change_artefact,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "type": "unknown_family",
            "loc": ["body", "family"],
            "msg": "Family unregistered doesn't exist",
            "input": "unregistered",
        }
    ]


@pytest.mark.parametrize("fields", [{}, {"sha256": ""}, {"sha256": " \t"}])
def test_create_artefact_rejects_empty_identity(
    test_client: TestClient, db_session: Session, artefact_request: dict[str, Any], fields: dict
):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request | {"family": "image"} | fields),
        Permission.change_artefact,
    )
    assert response.status_code == 422
    assert db_session.query(Artefact).count() == 0


@pytest.mark.parametrize("stage", ["custom-stage", ""])
def test_create_artefact_accepts_string_stages(
    test_client: TestClient, artefact_request: dict[str, Any], stage: str
) -> None:
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json=artefact_request | {"stage": stage}),
        Permission.change_artefact,
    )
    assert response.status_code == 200
    assert response.json()["stage"] == stage


def test_create_artefact_requires_identity(test_client: TestClient, db_session: Session):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json={}), Permission.change_artefact
    )
    assert response.status_code == 422
    assert db_session.query(Artefact).count() == 0


def test_get_artefacts_ignores_archived(generator: DataGenerator, test_client: TestClient):
    a1 = generator.gen_artefact(
        stage="proposed",
        family="deb",
        name="linux-raspi",
        version="2",
        series="noble",
    )
    a2 = generator.gen_artefact(
        stage="beta",
        family="snap",
        name="pi-kernel",
        version="2",
        store="ubuntu",
        track="latest",
    )
    a3 = generator.gen_artefact(
        stage="beta",
        family="charm",
        name="postgresql",
        version="2",
        track="latest",
    )

    generator.gen_artefact(
        stage="proposed",
        family="deb",
        name="linux-raspi",
        version="1",
        series="noble",
        archived=True,
    )
    generator.gen_artefact(
        stage="beta",
        family="snap",
        name="pi-kernel",
        version="1",
        store="ubuntu",
        track="latest",
        archived=True,
    )
    generator.gen_artefact(
        stage="beta",
        family="charm",
        name="postgresql",
        version="1",
        track="latest",
        archived=True,
    )

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    _assert_get_artefacts_response(response.json(), [a1, a2, a3])


@pytest.mark.parametrize(
    "artefact",
    [
        {
            "family": "deb",
            "stage": "proposed",
            "name": "server:linux-generic",
            "series": "noble",
        },
        {
            "family": "snap",
            "stage": "beta",
            "name": "core",
            "track": "latest",
            "store": "ubuntu",
        },
    ],
)
def test_get_artefacts_returns_latest_on_each_stage(generator: DataGenerator, test_client: TestClient, artefact: dict):
    """If multiple versions of an artefact exist on the same stage, return the latest"""
    generator.gen_artefact(**artefact, version="1")
    new = generator.gen_artefact(**artefact, version="2")

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": artefact["family"]}),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    _assert_get_artefacts_response(response.json(), [new])


def test_get_relevant_image_artefacts(test_client: TestClient, generator: DataGenerator):
    old_image = generator.gen_image()
    new_image = generator.gen_image(
        sha256="someothersha256",
        version="20250101",
        created_at=old_image.created_at + timedelta(days=1),
    )

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": "image"}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    response_data = response.json()
    assert len(response_data) == 1
    assert response_data[0]["sha256"] == new_image.sha256


def test_get_artefacts_treats_branches_as_unique(
    test_client: TestClient,
    generator: DataGenerator,
):
    generator.gen_artefact("beta")
    generator.gen_artefact("beta", branch="test-branch")

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts"),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    response_data = response.json()
    assert len(response_data) == 2


def test_get_charm_artefacts_returns_all_non_archived(
    test_client: TestClient,
    generator: DataGenerator,
):
    """Charm family should return all non-archived artefacts, not just the latest"""
    a1 = generator.gen_artefact(
        stage="beta",
        family="charm",
        name="postgresql",
        version="1",
        track="latest",
        branch="main",
        archived=False,
    )
    a2 = generator.gen_artefact(
        stage="beta",
        family="charm",
        name="postgresql",
        version="2",
        track="latest",
        branch="main",
        archived=False,
    )
    # This one is archived, so shouldn't be returned
    generator.gen_artefact(
        stage="beta",
        family="charm",
        name="postgresql",
        version="0",
        track="latest",
        branch="main",
        archived=True,
    )

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": "charm"}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    response_data = response.json()
    assert len(response_data) == 2
    returned_ids = {r["id"] for r in response_data}
    assert returned_ids == {a1.id, a2.id}


def test_get_artefact(test_client: TestClient, generator: DataGenerator):
    """Should be able to fetch an existing artefact"""
    u = generator.gen_user()
    a = generator.gen_artefact(
        "edge",
        status=ArtefactStatus.APPROVED,
        bug_link="localhost/bug",
        due_date=date(2024, 12, 24),
        reviewers=[u],
    )

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{a.id}"),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    _assert_get_artefact_response(response.json(), a)


def test_get_artefact_includes_attributes(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact(attributes={"foo": "bar"})

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact.id}"),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    assert response.json()["attributes"] == {"foo": "bar"}


def test_get_artefact_environment_reviews_counts_only_latest_build(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(artefact=a, revision=1)
    e = generator.gen_environment()
    # Test Execution for the first artefact build
    generator.gen_artefact_build_environment_review(ab, e)

    ab_second = generator.gen_artefact_build(artefact=a, revision=2)
    # Test Execution for the second artefact build
    generator.gen_artefact_build_environment_review(
        ab_second,
        e,
        review_decision=[ArtefactBuildEnvironmentReviewDecision.APPROVED_ALL_TESTS_PASS],
    )

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{a.id}"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    # Verify only the counts of the latest build is returned
    assert response.json()["all_environment_reviews_count"] == 1
    assert response.json()["completed_environment_reviews_count"] == 1


def test_get_artefact_environment_reviews_counts(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment()
    er = generator.gen_artefact_build_environment_review(ab, e)

    # Verify completed test execution count is zero, it is not reviewed yet
    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{a.id}"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json()["all_environment_reviews_count"] == 1
    assert response.json()["completed_environment_reviews_count"] == 0

    er.review_decision = [ArtefactBuildEnvironmentReviewDecision.APPROVED_ALL_TESTS_PASS]
    db_session.commit()
    db_session.refresh(er)

    # Verify completed test execution count is one, it is reviewed
    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{a.id}"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json()["all_environment_reviews_count"] == 1
    assert response.json()["completed_environment_reviews_count"] == 1


def test_artefact_signoff_approve(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate")

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"status": ArtefactStatus.APPROVED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.status == ArtefactStatus.APPROVED


@pytest.mark.parametrize("family", ["snap", "deb", "charm", "image", "solution"])
@pytest.mark.parametrize("has_build", [False, True])
def test_artefact_signoff_allows_no_environment_reviews(
    test_client: TestClient, generator: DataGenerator, family: str, has_build: bool
) -> None:
    artefact = generator.gen_artefact(family=family)
    if has_build:
        generator.gen_artefact_build(artefact)

    response = make_authenticated_request(
        lambda: test_client.patch(f"/v1/artefacts/{artefact.id}", json={"status": ArtefactStatus.APPROVED}),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.status == ArtefactStatus.APPROVED


def test_artefact_signoff_disallow_approve(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("env1")
    generator.gen_artefact_build_environment_review(ab, e)
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"status": ArtefactStatus.APPROVED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 400


def test_artefact_signoff_disallow_reject(test_client: TestClient, test_execution: TestExecution):
    artefact_id = test_execution.artefact_build.artefact_id
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact_id}",
            json={"status": ArtefactStatus.MARKED_AS_FAILED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 400


def test_patch_artefact_updates_attributes(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact(family="snap", track="latest", store="ubuntu", attributes={"old": "value"})
    expected = {"new": "value", "nested": {"key": "value"}, "track": "latest", "store": "ubuntu"}

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"attributes": {"new": "value", "nested": {"key": "value"}, "track": "other"}},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["attributes"] == expected

    get_response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact.id}"),
        Permission.view_artefact,
    )
    assert get_response.json()["attributes"] == expected


def test_patch_artefact_without_attributes_preserves_existing_attributes(
    test_client: TestClient,
    generator: DataGenerator,
):
    artefact = generator.gen_artefact(attributes={"keep": "me"})

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"comment": "updated comment"},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["attributes"] == {"keep": "me"}


def test_patch_artefact_with_explicit_null_attributes_keeps_only_flat_fields(
    test_client: TestClient,
    generator: DataGenerator,
):
    artefact = generator.gen_artefact(family="deb", series="noble", repo="main", attributes={"old": "value"})
    expected = {"series": "noble", "repo": "main"}

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"attributes": None},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["attributes"] == expected

    get_response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact.id}"),
        Permission.view_artefact,
    )
    assert get_response.json()["attributes"] == expected


def test_patch_artefact_replaces_expected_environments(test_client: TestClient, generator: DataGenerator):
    old_environment = generator.gen_environment(name="old", architecture="amd64")
    expected_environment = generator.gen_environment(name="expected", architecture="arm64")
    artefact = generator.gen_artefact(expected_environments=[old_environment])

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"expected_environments": [{"name": "expected", "architecture": "arm64"}]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["expected_environments"] == [
        {"id": expected_environment.id, "name": "expected", "architecture": "arm64"}
    ]

    response = make_authenticated_request(
        lambda: test_client.patch(f"/v1/artefacts/{artefact.id}", json={"expected_environments": []}),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["expected_environments"] == []
    assert response.json()["missing_expected_environments"] == []


@pytest.mark.parametrize(
    ("name", "architecture"),
    [
        ("e" * 201, "amd64"),
        ("expected", "a" * 101),
    ],
)
def test_patch_artefact_rejects_overlong_expected_environment_fields(
    test_client: TestClient,
    generator: DataGenerator,
    name: str,
    architecture: str,
):
    artefact = generator.gen_artefact()

    response = test_client.patch(
        f"/v1/artefacts/{artefact.id}",
        json={"expected_environments": [{"name": name, "architecture": architecture}]},
    )

    assert response.status_code == 422


def test_missing_expected_environments_checks_latest_builds(test_client: TestClient, generator: DataGenerator):
    latest_environment = generator.gen_environment(name="latest", architecture="amd64")
    old_build_environment = generator.gen_environment(name="old-build", architecture="amd64")
    artefact = generator.gen_artefact(expected_environments=[latest_environment, old_build_environment])
    old_build = generator.gen_artefact_build(artefact, revision=1)
    latest_build = generator.gen_artefact_build(artefact, revision=2)
    generator.gen_test_execution(old_build, old_build_environment)
    generator.gen_test_execution(latest_build, latest_environment)

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact.id}"),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    assert [environment["name"] for environment in response.json()["missing_expected_environments"]] == ["old-build"]


def test_missing_expected_environments_sorts_null_revision_after_zero(
    test_client: TestClient,
    generator: DataGenerator,
):
    null_revision_environment = generator.gen_environment(name="null-revision")
    zero_revision_environment = generator.gen_environment(name="zero-revision")
    artefact = generator.gen_artefact(
        family="deb",
        expected_environments=[null_revision_environment, zero_revision_environment],
    )
    null_revision_build = generator.gen_artefact_build(artefact, revision=None)
    zero_revision_build = generator.gen_artefact_build(artefact, revision=0)
    generator.gen_test_execution(null_revision_build, null_revision_environment)
    generator.gen_test_execution(zero_revision_build, zero_revision_environment)

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact.id}"),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    assert [environment["name"] for environment in response.json()["missing_expected_environments"]] == [
        "null-revision"
    ]


def test_get_artefacts_skips_execution_query_without_expected_environments(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    artefact = generator.gen_artefact()
    build = generator.gen_artefact_build(artefact)
    generator.gen_test_execution(build, generator.gen_environment())
    statements: list[str] = []
    connection = db_session.connection()

    def record(_connection: object, _cursor: object, statement: str, *_: object) -> None:
        statements.append(statement)

    event.listen(connection, "before_cursor_execute", record)
    try:
        response = make_authenticated_request(
            lambda: test_client.get("/v1/artefacts", params={"family": "snap"}),
            Permission.view_artefact,
        )
    finally:
        event.remove(connection, "before_cursor_execute", record)

    assert response.status_code == 200
    assert next(item for item in response.json() if item["id"] == artefact.id)["missing_expected_environments"] == []
    assert not any("from test_execution" in statement.lower() for statement in statements)


def test_artefact_signoff_ignore_old_build_on_approve(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate")
    build1 = generator.gen_artefact_build(artefact, revision=1)
    build2 = generator.gen_artefact_build(artefact, revision=1, architecture="arm64")
    build3 = generator.gen_artefact_build(artefact, revision=2)
    environment = generator.gen_environment()
    generator.gen_artefact_build_environment_review(build1, environment)
    generator.gen_artefact_build_environment_review(
        build2,
        environment,
        review_decision=[ArtefactBuildEnvironmentReviewDecision.APPROVED_ALL_TESTS_PASS],
    )
    generator.gen_artefact_build_environment_review(
        build3,
        environment,
        review_decision=[ArtefactBuildEnvironmentReviewDecision.APPROVED_ALL_TESTS_PASS],
    )

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"status": ArtefactStatus.APPROVED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.status == ArtefactStatus.APPROVED


def test_artefact_signoff_ignore_old_build_on_reject(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate")
    build_1 = generator.gen_artefact_build(artefact, revision=1)
    build_2 = generator.gen_artefact_build(artefact, revision=2)
    environment = generator.gen_environment()
    generator.gen_test_execution(build_1, environment)
    generator.gen_test_execution(build_2, environment)
    generator.gen_artefact_build_environment_review(
        build_1,
        environment,
        review_decision=[ArtefactBuildEnvironmentReviewDecision.REJECTED],
    )
    generator.gen_artefact_build_environment_review(build_2, environment)

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"status": ArtefactStatus.MARKED_AS_FAILED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 400


def test_artefact_rejection_requires_comment(test_client: TestClient, test_execution: TestExecution):
    # Reject an environment as that's required to reject an artefact
    test_execution.artefact_build.environment_reviews[0].review_decision = [
        ArtefactBuildEnvironmentReviewDecision.REJECTED
    ]

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{test_execution.artefact_build.artefact_id}",
            json={"status": ArtefactStatus.MARKED_AS_FAILED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 400

    test_execution.artefact_build.artefact.comment = "some comment"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{test_execution.artefact_build.artefact_id}",
            json={"status": ArtefactStatus.MARKED_AS_FAILED},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert test_execution.artefact_build.artefact.status == ArtefactStatus.MARKED_AS_FAILED


def test_artefact_archive(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate", archived=False)

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"archived": True},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.archived


def test_artefact_unarchive(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate", archived=True)

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"archived": False},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert not artefact.archived


def test_artefact_promote(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("candidate")

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"stage": "stable"},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.stage == "stable"


def test_artefact_promote_custom_stage(
    test_client: TestClient,
    generator: DataGenerator,
):
    artefact = generator.gen_artefact()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"stage": "unknown"},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.stage == "unknown"


def test_artefact_stage_is_limited_to_database_length(
    test_client: TestClient,
    generator: DataGenerator,
):
    artefact = generator.gen_artefact()
    with override_permissions(Permission.change_artefact):
        response = test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"stage": "s" * 101},
        )
    assert response.status_code == 422


def test_artefact_promote_solution_valid_stage(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact(stage="candidate", family="solution")

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{artefact.id}",
            json={"stage": "stable"},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert artefact.stage == "stable"


def test_update_artefact_comment(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    comment = "Updated comment"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"comment": comment},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.comment == comment


def test_update_artefact_comment_as_user_with_permission(
    test_client: TestClient,
    generator: DataGenerator,
    create_session_cookie: Callable[[int], str],
):
    """Test that a user with the appropriate permission as determined by their teams can update an artefact's comment,
    rather than having permission denied due to AMR checks.
    """
    artefact = generator.gen_artefact()
    team = generator.gen_team(name="test-team", permissions=[Permission.change_artefact])
    user = generator.gen_user(name="user", teams=[team])
    authenticate_user(test_client, user, generator, create_session_cookie)
    response = test_client.patch(
        f"/v1/artefacts/{artefact.id}",
        headers={"X-CSRF-Token": "1"},
        json={"comment": "Updated comment"},
    )

    assert response.status_code == 200
    assert artefact.comment == "Updated comment"


def test_update_artefact_jira_issue(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    jira_issue = "TEST-123"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"jira_issue": jira_issue},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["jira_issue"] == jira_issue
    assert a.jira_issue == jira_issue


def test_clear_artefact_jira_issue(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    a.jira_issue = "TEST-123"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"jira_issue": None},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["jira_issue"] is None
    assert a.jira_issue is None


def test_omit_jira_issue_preserves_value(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    a.jira_issue = "TEST-123"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"comment": "Updated comment"},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert response.json()["jira_issue"] == "TEST-123"
    assert a.jira_issue == "TEST-123"


def test_update_artefact_reviewer(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    u = generator.gen_user()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [u.id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == [u]


def test_update_artefact_reviewer_legacy_assignee_id(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    u = generator.gen_user()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"assignee_id": u.id},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == [u]


def test_update_artefact_reviewer_nonexistent_user(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    nonexistent_user_id = 99999

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [nonexistent_user_id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 422
    assert "User with id 99999 not found" in response.json()["detail"]


def test_update_artefact_reviewer_clear(test_client: TestClient, generator: DataGenerator):
    u = generator.gen_user()
    a = generator.gen_artefact(reviewers=[u])

    # Verify reviewer is set initially
    assert a.reviewers == [u]

    # Clear the reviewer
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": None},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == []


def test_update_artefact_reviewer_clear_legacy_assignee_id(test_client: TestClient, generator: DataGenerator):
    u = generator.gen_user()
    a = generator.gen_artefact(reviewers=[u])

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"assignee_id": None},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == []


def test_update_artefact_reviewer_by_email(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    u = generator.gen_user()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_emails": [u.email]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == [u]


def test_update_artefact_reviewer_legacy_assignee_email(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    u = generator.gen_user()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"assignee_email": u.email},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == [u]


def test_update_artefact_reviewer_by_email_nonexistent(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    nonexistent_email = "nonexistent@example.com"

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_emails": [nonexistent_email]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 422
    expected_msg = f"User with email '{nonexistent_email}' not found"
    assert expected_msg in response.json()["detail"]


def test_update_artefact_reviewer_clear_by_email(test_client: TestClient, generator: DataGenerator):
    u = generator.gen_user()
    a = generator.gen_artefact(reviewers=[u])

    # Verify reviewer is set initially
    assert a.reviewers == [u]

    # Clear the reviewer using email
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_emails": None},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == []


def test_update_artefact_clear_multiple_reviewers(test_client: TestClient, generator: DataGenerator):
    """Test updating an artefact with multiple reviewers, removing some of them"""
    users = [generator.gen_user(email=f"user{i}@email.com") for i in range(3)]
    a = generator.gen_artefact(reviewers=users)

    # Verify all 3 reviewers are set initially
    assert a.reviewers == users

    # Update to keep only users 0 and 2 (remove user 1)
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [users[0].id, users[2].id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == [users[0], users[2]]


def test_update_artefact_reviewer_both_id_and_email_error(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    u = generator.gen_user()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={
                "reviewer_ids": [u.id],
                "reviewer_emails": [u.email],
            },
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 422
    expected_msg = "Cannot specify both reviewer_ids and reviewer_emails"
    assert expected_msg in response.json()["detail"]


def test_update_artefact_multiple_reviewers_by_id(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()
    users = [generator.gen_user(email=f"user{i}@email.com") for i in range(3)]

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={
                "reviewer_ids": [u.id for u in users],
            },
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == users


def test_update_artefact_multiple_reviewers_by_email(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact()

    users = [generator.gen_user(email=f"user{i}@email.com") for i in range(3)]

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={
                "reviewer_emails": [u.email for u in users],
            },
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert a.reviewers == users


def test_patch_artefact_new_reviewer_creates_notification(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    """Patching an artefact with new reviewers should create notifications"""
    a = generator.gen_artefact()
    u = generator.gen_user()

    # Clear existing notifications
    db_session.query(Notification).delete()
    db_session.commit()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [u.id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200

    # Verify notification was created
    notifications = (
        db_session.query(Notification)
        .filter(
            Notification.user_id == u.id,
            Notification.notification_type == NotificationType.USER_ASSIGNED_ARTEFACT_REVIEW,
        )
        .all()
    )
    assert len(notifications) == 1


def test_patch_artefact_existing_reviewer_no_new_notification(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    """Patching an artefact with existing reviewers should not create duplicate notifications"""
    u = generator.gen_user()
    a = generator.gen_artefact(reviewers=[u])

    # Clear existing notifications
    db_session.query(Notification).delete()
    db_session.commit()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [u.id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200

    # Verify NO notification was created (reviewer already existed)
    notifications = (
        db_session.query(Notification)
        .filter(
            Notification.user_id == u.id,
            Notification.notification_type == NotificationType.USER_ASSIGNED_ARTEFACT_REVIEW,
        )
        .all()
    )
    assert len(notifications) == 0


def test_patch_artefact_clear_reviewers_no_notification(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    """Clearing artefact reviewers should not create notifications"""
    u = generator.gen_user()
    a = generator.gen_artefact(reviewers=[u])

    # Clear existing notifications
    db_session.query(Notification).delete()
    db_session.commit()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": []},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200

    # Verify NO notifications were created
    notifications = (
        db_session.query(Notification)
        .filter(
            Notification.notification_type == NotificationType.USER_ASSIGNED_ARTEFACT_REVIEW,
        )
        .all()
    )
    assert len(notifications) == 0


def test_update_artefact_add_multiple_reviewers(test_client: TestClient, generator: DataGenerator, db_session: Session):
    """Test adding multiple new reviewers, verify notifications only for new ones"""
    # Create 1 existing reviewer
    u_existing = generator.gen_user(email="existing@email.com")

    # Create 2 new reviewers
    u_new1 = generator.gen_user(email="new1@email.com")
    u_new2 = generator.gen_user(email="new2@email.com")

    # Create artefact with only existing reviewer
    a = generator.gen_artefact(reviewers=[u_existing])

    # Clear existing notifications
    db_session.query(Notification).delete()
    db_session.commit()

    # Add all 3 reviewers (1 existing + 2 new)
    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_ids": [u_existing.id, u_new1.id, u_new2.id]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200
    assert set(a.reviewers) == {u_existing, u_new1, u_new2}

    # Verify notifications only for new reviewers
    notifications = (
        db_session.query(Notification)
        .filter(
            Notification.notification_type == NotificationType.USER_ASSIGNED_ARTEFACT_REVIEW,
        )
        .all()
    )

    assert len(notifications) == 2
    notification_user_ids = {n.user_id for n in notifications}
    assert notification_user_ids == {u_new1.id, u_new2.id}
    assert u_existing.id not in notification_user_ids


def test_patch_artefact_new_reviewer_by_email_creates_notification(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    """Patching an artefact with new reviewers via email should create notifications"""
    a = generator.gen_artefact()
    u = generator.gen_user(email="reviewer@example.com")

    # Clear existing notifications
    db_session.query(Notification).delete()
    db_session.commit()

    response = make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/artefacts/{a.id}",
            json={"reviewer_emails": [u.email]},
        ),
        Permission.change_artefact,
    )

    assert response.status_code == 200

    # Verify notification was created
    notifications = (
        db_session.query(Notification)
        .filter(
            Notification.user_id == u.id,
            Notification.notification_type == NotificationType.USER_ASSIGNED_ARTEFACT_REVIEW,
        )
        .all()
    )
    assert len(notifications) == 1


def test_get_artefact_versions(test_client: TestClient, generator: DataGenerator):
    artefact1 = generator.gen_artefact("beta", version="1")
    artefact2 = generator.gen_artefact("beta", version="2")
    artefact3 = generator.gen_artefact("beta", version="3", branch="test")

    expected_result = [
        {"version": "2", "artefact_id": artefact2.id},
        {"version": "1", "artefact_id": artefact1.id},
    ]

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact1.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == expected_result

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact2.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == expected_result

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{artefact3.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == [{"version": "3", "artefact_id": artefact3.id}]


def test_get_artefact_versions_does_not_mix_families(test_client: TestClient, generator: DataGenerator):
    """Artefacts of different families sharing the same name (and otherwise-blank family-specific
    fields) must not be mixed together in each other's version history."""
    snap = generator.gen_artefact(family="snap", name="shared-name", version="1")
    solution = generator.gen_artefact(family="solution", name="shared-name", version="2")

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{snap.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == [{"version": "1", "artefact_id": snap.id}]

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{solution.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == [{"version": "2", "artefact_id": solution.id}]


def test_get_artefact_versions_solution_ignores_legacy_family_fields(test_client: TestClient, generator: DataGenerator):
    """A solution's version history is keyed on (name, family) only, so legacy solutions with
    non-empty track/source are grouped with newer rows that leave those columns blank."""
    legacy = generator.gen_artefact(family="solution", name="my-solution", version="1", track="1.32", source="some-sha")
    new = generator.gen_artefact(family="solution", name="my-solution", version="2")

    expected_result = [
        {"version": "2", "artefact_id": new.id},
        {"version": "1", "artefact_id": legacy.id},
    ]

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{legacy.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == expected_result

    response = make_authenticated_request(
        lambda: test_client.get(f"/v1/artefacts/{new.id}/versions"),
        Permission.view_artefact,
    )
    assert response.status_code == 200
    assert response.json() == expected_result


def test_get_artefact_history_default_filters(test_client: TestClient, generator: DataGenerator):
    charm_latest_1 = generator.gen_artefact(
        family="charm",
        name="postgresql-k8s",
        version="499",
        track="latest",
        stage="edge",
    )
    charm_latest_2 = generator.gen_artefact(
        family="charm",
        name="postgresql-k8s",
        version="498",
        track="latest",
        stage="beta",
    )

    # Different family should be excluded by default family=charm
    generator.gen_artefact(
        family="snap",
        name="postgresql-k8s",
        version="999",
        track="latest",
        stage="edge",
    )
    # Different track should be excluded by default track=latest
    generator.gen_artefact(
        family="charm",
        name="postgresql-k8s",
        version="497",
        track="2.0",
        stage="stable",
    )

    response = make_authenticated_request(
        lambda: test_client.get(
            "/v1/artefacts/history",
            params={"name": "postgresql-k8s", "family": "charm", "offset": 0},
        ),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert [item["artefact_id"] for item in body["items"]] == [charm_latest_2.id, charm_latest_1.id]
    assert [item["version"] for item in body["items"]] == ["498", "499"]


def test_get_artefact_history_limit(test_client: TestClient, generator: DataGenerator):
    for i in range(20):
        generator.gen_artefact(
            family="charm",
            name="postgresql-k8s",
            version=str(i),
            track="latest",
            stage="edge",
        )

    response = make_authenticated_request(
        lambda: test_client.get(
            "/v1/artefacts/history",
            params={"name": "postgresql-k8s", "family": "charm", "limit": 5, "offset": 0},
        ),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 5
    assert len(body["items"]) == 5
    assert [item["version"] for item in body["items"]] == ["19", "18", "17", "16", "15"]


def test_get_artefact_history_filters_by_stage(test_client: TestClient, generator: DataGenerator):
    generator.gen_artefact(
        family="charm",
        name="mysql-k8s",
        version="2",
        track="latest",
        stage="edge",
    )
    beta = generator.gen_artefact(
        family="charm",
        name="mysql-k8s",
        version="1",
        track="latest",
        stage="beta",
    )

    response = make_authenticated_request(
        lambda: test_client.get(
            "/v1/artefacts/history",
            params={"name": "mysql-k8s", "family": "charm", "stage": "beta", "offset": 0},
        ),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["items"][0]["artefact_id"] == beta.id
    assert body["items"][0]["stage"] == "beta"


def _assert_get_artefacts_response(response_json: list[dict[str, Any]], artefacts: list[Artefact]) -> None:
    for r, a in zip(sorted(response_json, key=itemgetter("id")), artefacts, strict=True):
        _assert_get_artefact_response(r, a)


def _assert_get_artefact_response(response: dict[str, Any], artefact: Artefact) -> None:
    assignee = None
    if artefact.reviewers:
        first_reviewer = artefact.reviewers[0]
        assignee = {
            "id": first_reviewer.id,
            "email": first_reviewer.email,
            "launchpad_email": first_reviewer.email,
            "launchpad_handle": first_reviewer.launchpad_handle,
            "name": first_reviewer.name,
        }

    expected = {
        "id": artefact.id,
        "name": artefact.name,
        "version": artefact.version,
        "track": artefact.track,
        "store": artefact.store,
        "branch": artefact.branch,
        "series": artefact.series,
        "repo": artefact.repo,
        "source": artefact.source,
        "stage": artefact.stage,
        "os": artefact.os,
        "release": artefact.release,
        "owner": artefact.owner,
        "sha256": artefact.sha256,
        "image_url": artefact.image_url,
        "status": artefact.status,
        "comment": artefact.comment,
        "attributes": artefact.attributes,
        "archived": artefact.archived,
        "family": artefact.family,
        "assignee": assignee,
        "reviewers": [],
        "due_date": (artefact.due_date.strftime("%Y-%m-%d") if artefact.due_date else None),
        "bug_link": artefact.bug_link,
        "jira_issue": artefact.jira_issue,
        "all_environment_reviews_count": artefact.all_environment_reviews_count,
        "completed_environment_reviews_count": artefact.completed_environment_reviews_count,  # noqa: E501
        "expected_environments": [
            {"id": env.id, "name": env.name, "architecture": env.architecture} for env in artefact.expected_environments
        ],
        "missing_expected_environments": [
            {"id": env.id, "name": env.name, "architecture": env.architecture}
            for env in artefact.missing_expected_environments
        ],
        "created_at": artefact.created_at.isoformat(),
    }
    if artefact.reviewers:
        expected["reviewers"] = [
            {
                "id": r.id,
                "email": r.email,
                "launchpad_email": r.email,
                "launchpad_handle": r.launchpad_handle,
                "name": r.name,
            }
            for r in artefact.reviewers
        ]
    assert response == expected


class TestArtefactPatchAMRPermissions:
    """Test AMR-based permission checking for patch_artefact endpoint"""

    def test_patch_artefact_with_amr_permission(
        self,
        test_client: TestClient,
        generator: DataGenerator,
    ):
        """User with matching AMR permission should be able to patch artefact"""
        # Create team and AMR
        team = generator.gen_team(name="snap-team")
        generator.gen_artefact_matching_rule(
            family="snap",
            stage="stable",
            teams=[team],
            grant_permissions=[Permission.change_artefact],
        )

        # Create user in team
        user = generator.gen_user(name="alice")
        user.teams = [team]
        user.is_admin = False
        generator._add_object(user)

        # Create matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        # Mock the user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated comment"},
            )
            assert response.status_code == 200
            assert response.json()["comment"] == "Updated comment"
        finally:
            del app.dependency_overrides[get_current_user]

    def test_patch_artefact_without_amr_permission_denied(self, test_client: TestClient, generator: DataGenerator):
        """User without matching AMR should be denied"""
        # Create two teams
        team_a = generator.gen_team(name="team-a")
        team_b = generator.gen_team(name="team-b")

        # Create AMR for team_a
        generator.gen_artefact_matching_rule(
            family="snap",
            stage="stable",
            teams=[team_a],
            grant_permissions=[Permission.change_artefact],
        )

        # Create user in team_b
        user = generator.gen_user(name="bob")
        user.teams = [team_b]
        user.is_admin = False
        generator._add_object(user)

        # Create matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        # Mock the user
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated"},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_patch_artefact_with_no_matching_amr_denied(self, test_client: TestClient, generator: DataGenerator):
        """User whose team has AMR but for different artefact should be denied"""
        # Create team and AMR for stable stage
        team = generator.gen_team(name="snap-team")
        generator.gen_artefact_matching_rule(
            family="snap",
            stage="stable",
            teams=[team],
            grant_permissions=[Permission.change_artefact],
        )

        # Create user in team
        user = generator.gen_user(name="charlie")
        user.teams = [team]
        user.is_admin = False
        generator._add_object(user)

        # Create artefact that doesn't match (different stage)
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="beta",
        )

        # Mock the user
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated"},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_patch_artefact_no_amr_no_permission_denied(self, test_client: TestClient, generator: DataGenerator):
        """User without matching AMR and no app permission should be denied"""
        # Create user with no teams
        user = generator.gen_user(name="david")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)

        # Create artefact with no AMRs
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Should be denied"},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_patch_artefact_no_amr_with_app_permission_allowed(self, test_client: TestClient, generator: DataGenerator):
        """User without matching AMR but with app permission should be allowed"""
        # Create artefact with no AMRs
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        # Test with app permission (using make_authenticated_request pattern)
        response = make_authenticated_request(
            lambda: test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated with app permission"},
            ),
            Permission.change_artefact,
        )
        assert response.status_code == 200
        assert response.json()["comment"] == "Updated with app permission"

    def test_patch_artefact_amr_not_matching_with_app_permission_allowed(
        self, test_client: TestClient, generator: DataGenerator
    ):
        """User without matching AMR but with app permission should be allowed even if AMRs exist"""
        # Create an AMR that doesn't match
        team = generator.gen_team(name="restricted-team")
        generator.gen_artefact_matching_rule(
            family="snap",
            stage="stable",
            teams=[team],
            grant_permissions=[Permission.change_artefact],
        )

        # Create artefact that matches the AMR (but user not in team)
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        # Test with app permission (using make_authenticated_request pattern)
        response = make_authenticated_request(
            lambda: test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated with app permission"},
            ),
            Permission.change_artefact,
        )
        assert response.status_code == 200
        assert response.json()["comment"] == "Updated with app permission"

    def test_patch_artefact_amr_not_matching_without_app_permission_denied(
        self, test_client: TestClient, generator: DataGenerator
    ):
        """User without matching AMR and no app permission should be denied"""
        # Create an AMR that doesn't match
        team = generator.gen_team(name="restricted-team")
        generator.gen_artefact_matching_rule(
            family="snap",
            stage="stable",
            teams=[team],
            grant_permissions=[Permission.change_artefact],
        )

        # Create user NOT in that team
        user = generator.gen_user(name="frank")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)

        # Create matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Should be denied"},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_patch_artefact_with_ignore_permissions_allowed(
        self, test_client: TestClient, generator: DataGenerator, monkeypatch: pytest.MonkeyPatch
    ):
        """User without permission but with IGNORE_PERMISSIONS set should be allowed"""
        # Create user with no special permissions
        user = generator.gen_user(name="grace")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)

        # Create artefact with no matching AMRs
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )

        app.dependency_overrides[get_current_user] = lambda: user

        try:
            # Mock IGNORE_PERMISSIONS to include change_artefact
            import test_observer.common.permissions as permissions_module

            monkeypatch.setattr(permissions_module, "IGNORE_PERMISSIONS", {"change_artefact"})

            response = test_client.patch(
                f"/v1/artefacts/{artefact.id}",
                json={"comment": "Updated despite no permissions"},
            )
            assert response.status_code == 200
            assert response.json()["comment"] == "Updated despite no permissions"
        finally:
            del app.dependency_overrides[get_current_user]


class TestArtefactDeletePermissions:
    def test_delete_artefact_with_permission(
        self,
        test_client: TestClient,
        generator: DataGenerator,
        db_session: Session,
    ):
        artefact = generator.gen_artefact(stage="beta")

        response = make_authenticated_request(
            lambda: test_client.delete(f"/v1/artefacts/{artefact.id}"),
            Permission.delete_artefact,
        )

        assert response.status_code == 204
        db_session.expire_all()
        assert db_session.get(Artefact, artefact.id) is None

    def test_delete_artefact_with_environment_reviews(
        self,
        test_client: TestClient,
        generator: DataGenerator,
        db_session: Session,
    ):
        artefact = generator.gen_artefact(stage="beta")
        build = generator.gen_artefact_build(artefact)
        environment = generator.gen_environment()
        review = generator.gen_artefact_build_environment_review(
            build,
            environment,
            review_decision=[],
        )
        test_case = generator.gen_test_case()
        test_execution = generator.gen_test_execution(
            build,
            environment,
            execution_metadata={"hardware": ["delete-cascade-device"]},
            relevant_links=[{"label": "logs", "url": "https://example.com/logs"}],
        )
        event = generator.gen_test_event(test_execution, "started")
        test_result = generator.gen_test_result(test_case, test_execution)
        issue = generator.gen_issue()
        attachment = IssueTestResultAttachment(issue=issue, test_result=test_result)
        generator._add_object(attachment)
        test_execution_id = test_execution.id
        event_id = event.id
        test_result_id = test_result.id
        relevant_link_id = test_execution.relevant_links[0].id
        metadata_id = test_execution.execution_metadata[0].id
        review_id = review.id
        attachment_id = attachment.id

        response = make_authenticated_request(
            lambda: test_client.delete(f"/v1/artefacts/{artefact.id}"),
            Permission.delete_artefact,
        )

        assert response.status_code == 204
        db_session.expire_all()
        assert db_session.get(ArtefactBuildEnvironmentReview, review_id) is None
        assert db_session.get(IssueTestResultAttachment, attachment_id) is None
        assert db_session.get(TestExecution, test_execution_id) is None
        assert db_session.get(TestEvent, event_id) is None
        assert db_session.get(TestResult, test_result_id) is None
        assert db_session.get(TestExecutionRelevantLink, relevant_link_id) is None
        assert db_session.get(TestExecutionMetadata, metadata_id) is None

    def test_delete_artefact_preserves_shared_execution_metadata(
        self,
        test_client: TestClient,
        generator: DataGenerator,
        db_session: Session,
    ):
        first_artefact = generator.gen_artefact(name="first-artefact", stage="beta")
        first_build = generator.gen_artefact_build(first_artefact)
        second_artefact = generator.gen_artefact(name="second-artefact", stage="beta")
        second_build = generator.gen_artefact_build(second_artefact)
        environment = generator.gen_environment()
        shared_values = {"hardware": ["shared-device"]}

        deleted_execution = generator.gen_test_execution(first_build, environment, execution_metadata=shared_values)
        retained_execution = generator.gen_test_execution(second_build, environment, execution_metadata=shared_values)
        shared_metadata_id = deleted_execution.execution_metadata[0].id
        retained_execution_id = retained_execution.id

        response = make_authenticated_request(
            lambda: test_client.delete(f"/v1/artefacts/{first_artefact.id}"),
            Permission.delete_artefact,
        )

        assert response.status_code == 204
        db_session.expire_all()
        assert db_session.get(TestExecutionMetadata, shared_metadata_id) is not None
        retained_execution_after_delete = db_session.get(TestExecution, retained_execution_id)
        assert retained_execution_after_delete is not None
        assert [(item.category, item.value) for item in retained_execution_after_delete.execution_metadata] == [
            ("hardware", "shared-device")
        ]

    def test_delete_artefact_removes_unshared_execution_metadata(
        self,
        test_client: TestClient,
        generator: DataGenerator,
        db_session: Session,
    ):
        artefact = generator.gen_artefact(name="sole-owner-artefact", stage="beta")
        build = generator.gen_artefact_build(artefact)
        environment = generator.gen_environment()
        execution = generator.gen_test_execution(
            build,
            environment,
            execution_metadata={"hardware": ["sole-owner-device"]},
        )
        metadata_id = execution.execution_metadata[0].id

        response = make_authenticated_request(
            lambda: test_client.delete(f"/v1/artefacts/{artefact.id}"),
            Permission.delete_artefact,
        )

        assert response.status_code == 204
        db_session.expire_all()
        assert db_session.get(TestExecutionMetadata, metadata_id) is None

    def test_delete_artefact_with_team_permission(self, test_client: TestClient, generator: DataGenerator):
        artefact = generator.gen_artefact(stage="beta")
        team = generator.gen_team(name="deletion-team")
        team.permissions = [Permission.delete_artefact]
        user = generator.gen_user(name="authorized")
        user.teams = [team]
        user.is_admin = False
        generator._add_object(user)
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.delete(f"/v1/artefacts/{artefact.id}")
            assert response.status_code == 204
        finally:
            del app.dependency_overrides[get_current_user]

    def test_delete_artefact_without_permission_denied(self, test_client: TestClient, generator: DataGenerator):
        artefact = generator.gen_artefact(stage="beta")
        user = generator.gen_user(name="unauthorized")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.delete(f"/v1/artefacts/{artefact.id}")
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_delete_artefact_admin_bypasses_permission(self, test_client: TestClient, generator: DataGenerator):
        artefact = generator.gen_artefact(stage="beta")
        user = generator.gen_user(name="admin")
        user.teams = []
        user.is_admin = True
        generator._add_object(user)
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.delete(f"/v1/artefacts/{artefact.id}")
            assert response.status_code == 204
        finally:
            del app.dependency_overrides[get_current_user]

    def test_delete_missing_artefact_returns_not_found(self, test_client: TestClient):
        response = test_client.delete("/v1/artefacts/999999")

        assert response.status_code == 404


def test_create_and_list_artefact_of_registered_family(
    test_client: TestClient, generator: DataGenerator, artefact_request: dict[str, Any]
):
    generator.gen_family("custom")

    response = make_authenticated_request(
        lambda: test_client.post("/v1/artefacts", json={**artefact_request, "family": "custom"}),
        Permission.change_artefact,
    )
    assert response.status_code == 200

    for params in ({}, {"family": "custom"}):
        listed = make_authenticated_request(
            partial(test_client.get, "/v1/artefacts", params=params),
            Permission.view_artefact,
        )
        assert listed.status_code == 200
        assert [a["id"] for a in listed.json() if a["family"] == "custom"] == [response.json()["id"]]


def test_get_artefacts_returns_latest_per_stage_for_registered_family(
    test_client: TestClient, generator: DataGenerator
):
    generator.gen_family("custom")
    generator.gen_artefact(stage="beta", family="custom", name="tool", version="1")
    latest_beta = generator.gen_artefact(stage="beta", family="custom", name="tool", version="2")
    stable = generator.gen_artefact(stage="stable", family="custom", name="tool", version="1")

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": "custom"}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    _assert_get_artefacts_response(response.json(), [latest_beta, stable])


def test_get_artefacts_for_registered_family_excludes_rows_sharing_latest_timestamp(
    test_client: TestClient, generator: DataGenerator
):
    generator.gen_family("custom")
    generator.gen_family("other")
    created_at = datetime(2026, 1, 1)
    expected = generator.gen_artefact(stage="beta", family="custom", name="tool", version="1", created_at=created_at)
    generator.gen_artefact(stage="beta", family="other", name="tool", version="2", created_at=created_at)
    generator.gen_artefact(
        stage="beta", family="custom", name="tool", version="3", created_at=created_at, archived=True
    )

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": "custom"}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    _assert_get_artefacts_response(response.json(), [expected])


@pytest.mark.parametrize("family", ["unregistered", ""])
def test_get_artefacts_unknown_family(test_client: TestClient, generator: DataGenerator, family: str):
    generator.gen_artefact()

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts", params={"family": family}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("family", ["unregistered", ""])
def test_get_artefact_history_unknown_family(test_client: TestClient, generator: DataGenerator, family: str):
    artefact = generator.gen_artefact()

    response = make_authenticated_request(
        lambda: test_client.get("/v1/artefacts/history", params={"name": artefact.name, "family": family}),
        Permission.view_artefact,
    )

    assert response.status_code == 200
    assert response.json() == {"count": 0, "items": []}
