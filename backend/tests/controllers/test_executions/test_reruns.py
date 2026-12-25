# Copyright 2024 Canonical Ltd.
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
# SPDX-FileCopyrightText: Copyright 2024 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

from collections.abc import Callable
from datetime import datetime
from operator import itemgetter
from typing import Any

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from httpx import Response

from test_observer.common.enums import Permission
from test_observer.controllers.applications.application_injection import (
    get_current_application,
)
from test_observer.data_access.models import Artefact, ArtefactMatchingRule, Environment, Team, TestExecution, User
from test_observer.data_access.models_enums import (
    TestResultStatus,
)
from test_observer.main import app
from test_observer.users.user_injection import get_current_user
from tests.conftest import authenticate_user, make_authenticated_request, override_permissions
from tests.data_generator import DataGenerator

reruns_url = "/v1/test-executions/reruns"

# ==============================================================================
# Fixtures and Helpers
# ==============================================================================


@pytest.fixture
def post(test_client: TestClient):
    def post_helper(data: Any) -> Response:  # noqa: ANN401
        # Determine if bulk permission is needed
        permissions = [Permission.change_rerun]
        if data and isinstance(data, dict):
            test_execution_ids = data.get("test_execution_ids", [])
            if (
                len(test_execution_ids) > 1
                or data.get("test_results_filters") is not None
                or data.get("test_executions_filters") is not None
            ):
                permissions.append(Permission.change_rerun_bulk)

        return make_authenticated_request(
            lambda: test_client.post(reruns_url, json=data),
            *permissions,
        )

    return post_helper


@pytest.fixture
def get(test_client: TestClient):
    def get_helper(
        family: str | None = None,
        limit: int | None = None,
        environment: str | None = None,
        environments: list[str] | None = None,
        environment_architecture: str | None = None,
        build_architecture: str | None = None,
        artefacts: list[str] | None = None,
        priorities: list[int] | None = None,
        priority_min: int | None = None,
        priority_max: int | None = None,
    ) -> Response:
        params: dict[str, str | int | list[str] | list[int]] = {}
        if family is not None:
            params["family"] = family
        if limit is not None:
            params["limit"] = limit
        if environment is not None:
            params["environment"] = environment
        if environments is not None:
            params["environments"] = environments
        if environment_architecture is not None:
            params["environment_architecture"] = environment_architecture
        if build_architecture is not None:
            params["build_architecture"] = build_architecture
        if artefacts is not None:
            params["artefacts"] = artefacts
        if priorities is not None:
            params["priorities"] = priorities
        if priority_min is not None:
            params["priority_min"] = priority_min
        if priority_max is not None:
            params["priority_max"] = priority_max
        return make_authenticated_request(
            lambda: test_client.get(reruns_url, params=params),
            Permission.view_rerun,
        )

    return get_helper


@pytest.fixture
def delete(test_client: TestClient):
    def delete_helper(data: Any) -> Response:  # noqa: ANN401
        # Determine if bulk permission is needed
        permissions = [Permission.change_rerun]
        if data and isinstance(data, dict):
            test_execution_ids = data.get("test_execution_ids", [])
            if (
                len(test_execution_ids) > 1
                or data.get("test_results_filters") is not None
                or data.get("test_executions_filters") is not None
            ):
                permissions.append(Permission.change_rerun_bulk)

        return make_authenticated_request(
            lambda: test_client.request("DELETE", reruns_url, json=data),
            *permissions,
        )

    return delete_helper


type Post = Callable[[Any], Response]
type Get = Callable[..., Response]
type Delete = Callable[[Any], Response]


def test_execution_to_pending_rerun(test_execution: TestExecution, priority: int = 0) -> dict:
    return_data = {
        "test_execution_id": test_execution.id,
        "ci_link": test_execution.ci_link,
        "family": test_execution.artefact_build.artefact.family,
        "priority": priority,
        "test_execution": {
            "id": test_execution.id,
            "ci_link": test_execution.ci_link,
            "c3_link": test_execution.c3_link,
            "relevant_links": [
                {"id": link.id, "label": link.label, "url": link.url} for link in test_execution.relevant_links
            ],
            "environment": {
                "id": test_execution.environment.id,
                "name": test_execution.environment.name,
                "architecture": test_execution.environment.architecture,
            },
            "status": test_execution.status.name,
            "test_plan": test_execution.test_plan.name,
            "is_rerun_requested": bool(test_execution.rerun_request),
            "rerun_priority": test_execution.rerun_request.priority if test_execution.rerun_request else None,
            "created_at": test_execution.created_at.isoformat(),
            "execution_metadata": {},
            "is_triaged": test_execution.is_triaged,
        },
        "artefact": {
            "id": test_execution.artefact_build.artefact.id,
            "name": test_execution.artefact_build.artefact.name,
            "version": test_execution.artefact_build.artefact.version,
            "track": test_execution.artefact_build.artefact.track,
            "store": test_execution.artefact_build.artefact.store,
            "branch": test_execution.artefact_build.artefact.branch,
            "series": test_execution.artefact_build.artefact.series,
            "repo": test_execution.artefact_build.artefact.repo,
            "source": test_execution.artefact_build.artefact.source,
            "os": test_execution.artefact_build.artefact.os,
            "release": test_execution.artefact_build.artefact.release,
            "sha256": test_execution.artefact_build.artefact.sha256,
            "image_url": test_execution.artefact_build.artefact.image_url,
            "owner": test_execution.artefact_build.artefact.owner,
            "stage": test_execution.artefact_build.artefact.stage,
            "status": test_execution.artefact_build.artefact.status.name,
            "comment": test_execution.artefact_build.artefact.comment,
            "archived": test_execution.artefact_build.artefact.archived,
            "assignee": (
                test_execution.artefact_build.artefact.reviewers[0]
                if test_execution.artefact_build.artefact.reviewers
                else None
            ),
            "reviewers": test_execution.artefact_build.artefact.reviewers,
            "due_date": test_execution.artefact_build.artefact.due_date,
            "bug_link": test_execution.artefact_build.artefact.bug_link,
            "jira_issue": test_execution.artefact_build.artefact.jira_issue,
            "all_environment_reviews_count": (test_execution.artefact_build.artefact.all_environment_reviews_count),
            "completed_environment_reviews_count": (
                test_execution.artefact_build.artefact.completed_environment_reviews_count
            ),
            "expected_environments": test_execution.artefact_build.artefact.expected_environments,
            "missing_expected_environments": test_execution.artefact_build.artefact.missing_expected_environments,
            "family": test_execution.artefact_build.artefact.family,
            "created_at": (test_execution.artefact_build.artefact.created_at.isoformat()),
            "attributes": test_execution.artefact_build.artefact.attributes,
        },
        "artefact_build": {
            "id": test_execution.artefact_build.id,
            "architecture": test_execution.artefact_build.architecture,
            "revision": test_execution.artefact_build.revision,
        },
    }
    return jsonable_encoder(return_data)


def without_server_fields(reruns: list[dict] | dict) -> list[dict] | dict:
    """Strip server-generated fields (e.g. created_at) before comparing to an expected dict."""
    if isinstance(reruns, list):
        return [{k: v for k, v in r.items() if k != "created_at"} for r in reruns]
    return {k: v for k, v in reruns.items() if k != "created_at"}


# ==============================================================================
# Basic POST Operations - Single ID
# ==============================================================================


def test_post_no_data_returns_422(test_client: TestClient):
    response = test_client.post(reruns_url, json=None)
    assert response.status_code == 422


def test_post_invalid_id_returns_404(post: Post):
    response = post({"test_execution_ids": [99999]})
    assert response.status_code == 404


def test_valid_post(post: Post, test_execution: TestExecution):
    test_execution.ci_link = "ci.link"
    response = post({"test_execution_ids": [test_execution.id]})

    assert response.status_code == 200
    assert without_server_fields(response.json()) == [test_execution_to_pending_rerun(test_execution)]


def test_post_with_valid_and_invalid_ids(post: Post, test_execution: TestExecution):
    test_execution.ci_link = "ci.link"
    response = post({"test_execution_ids": [test_execution.id, test_execution.id + 1]})
    assert response.status_code == 207


# ==============================================================================
# Basic GET Operations
# ==============================================================================


def test_get_returns_200_with_empty_list(get: Get):
    response = get()
    assert response.status_code == 200
    assert response.json() == []


def test_get_after_one_post(get: Get, post: Post, test_execution: TestExecution):
    test_execution.ci_link = "ci.link"

    post({"test_execution_ids": [test_execution.id]})

    assert without_server_fields(get().json()) == [test_execution_to_pending_rerun(test_execution)]


def test_get_returns_created_at(get: Get, post: Post, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id]})

    rerun = get().json()[0]
    assert "created_at" in rerun
    datetime.fromisoformat(rerun["created_at"])


def test_get_after_two_identical_posts(get: Get, post: Post, test_execution: TestExecution):
    test_execution.ci_link = "ci.link"

    post({"test_execution_ids": [test_execution.id]})
    post({"test_execution_ids": [test_execution.id]})

    assert without_server_fields(get().json()) == [test_execution_to_pending_rerun(test_execution)]


def test_get_after_two_different_posts(get: Get, post: Post, test_execution: TestExecution, generator: DataGenerator):
    te1 = test_execution
    te1.ci_link = "ci1.link"

    e2 = generator.gen_environment("desktop")
    te2 = generator.gen_test_execution(te1.artefact_build, e2, ci_link="ci2.link")

    post({"test_execution_ids": [te1.id]})
    post({"test_execution_ids": [te2.id]})

    assert without_server_fields(get().json()) == [
        test_execution_to_pending_rerun(te1),
        test_execution_to_pending_rerun(te2),
    ]


def test_get_after_post_with_two_test_execution_ids(get: Get, post: Post, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("e1")
    e2 = generator.gen_environment("e2")
    te1 = generator.gen_test_execution(ab, e1, ci_link="ci1.link")
    te2 = generator.gen_test_execution(ab, e2, ci_link="ci2.link")

    post({"test_execution_ids": [te1.id, te2.id]})

    assert sorted(without_server_fields(get().json()), key=itemgetter("test_execution_id")) == [
        test_execution_to_pending_rerun(te1),
        test_execution_to_pending_rerun(te2),
    ]


def test_get_with_limit(get: Get, post: Post, test_execution: TestExecution, generator: DataGenerator):
    te1 = test_execution
    te2 = generator.gen_test_execution(te1.artefact_build, te1.environment)

    post({"test_execution_ids": [te1.id]})
    post({"test_execution_ids": [te2.id]})

    assert without_server_fields(get(limit=1).json()) == [test_execution_to_pending_rerun(te1)]


# ==============================================================================
# Basic DELETE Operations
# ==============================================================================


def test_post_delete_get(get: Get, post: Post, delete: Delete, test_execution: TestExecution):
    test_execution.ci_link = "ci.link"
    post({"test_execution_ids": [test_execution.id]})
    response = delete({"test_execution_ids": [test_execution.id]})

    assert response.status_code == 200
    assert get().json() == []


def test_delete_with_multiple_test_executions_same_composite_key(
    get: Get, post: Post, delete: Delete, generator: DataGenerator
):
    """Test deleting when multiple test executions share the same composite key"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")

    # Create three test executions with the same composite key
    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")
    te3 = generator.gen_test_execution(ab, e, ci_link="http://ci3")

    # Create rerun request (only one should be created for all three)
    post({"test_execution_ids": [te1.id, te2.id, te3.id]})

    # Verify only one rerun request exists
    reruns = get().json()
    assert len(reruns) == 1

    # Delete using just the first test execution ID
    delete({"test_execution_ids": [te1.id]})

    # Should delete the shared rerun request
    assert get().json() == []


def test_delete_with_multiple_different_composite_keys(get: Get, post: Post, delete: Delete, generator: DataGenerator):
    """Test deleting multiple rerun requests with different composite keys"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)

    e1 = generator.gen_environment("env1")
    e2 = generator.gen_environment("env2")
    e3 = generator.gen_environment("env3")

    te1 = generator.gen_test_execution(ab, e1, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e2, ci_link="http://ci2")
    te3 = generator.gen_test_execution(ab, e3, ci_link="http://ci3")

    # Create three different rerun requests
    post({"test_execution_ids": [te1.id, te2.id, te3.id]})
    assert len(get().json()) == 3

    # Delete two of them
    delete({"test_execution_ids": [te1.id, te2.id]})

    # Only te3's rerun request should remain
    remaining = get().json()
    assert len(remaining) == 1
    assert remaining[0]["test_execution_id"] == te3.id


def test_delete_partial_match(get: Get, post: Post, delete: Delete, generator: DataGenerator):
    """Test deleting when only some test_execution_ids match rerun requests"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")

    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")

    # Create rerun request for te1
    post({"test_execution_ids": [te1.id]})
    assert len(get().json()) == 1

    # Try to delete with te2.id (which shares the composite key with te1)
    delete({"test_execution_ids": [te2.id]})

    # Should delete because te2 has the same composite key as te1
    assert get().json() == []


def test_delete_non_matching_composite_keys(get: Get, post: Post, delete: Delete, generator: DataGenerator):
    """Test deleting with test_execution_ids that don't match any rerun requests"""
    a = generator.gen_artefact("beta")
    ab1 = generator.gen_artefact_build(a, architecture="arm64")
    ab2 = generator.gen_artefact_build(a, architecture="amd64")
    e = generator.gen_environment("test-env")

    te1 = generator.gen_test_execution(ab1, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab2, e, ci_link="http://ci2")

    # Create rerun request for te1
    post({"test_execution_ids": [te1.id]})
    assert len(get().json()) == 1

    # Try to delete with te2.id (different artefact_build_id)
    delete({"test_execution_ids": [te2.id]})

    # te1's rerun request should still exist
    remaining = get().json()
    assert len(remaining) == 1
    assert remaining[0]["test_execution_id"] == te1.id


# ==============================================================================
# GET with Filters
# ==============================================================================


def test_get_with_family(get: Get, post: Post, test_execution: TestExecution, generator: DataGenerator):
    te1 = test_execution
    a = generator.gen_artefact("beta", family="charm")
    ab = generator.gen_artefact_build(a)
    e2 = generator.gen_environment("e2")
    te2 = generator.gen_test_execution(ab, e2)

    post({"test_execution_ids": [te1.id]})
    post({"test_execution_ids": [te2.id]})

    assert without_server_fields(get(family="snap").json()) == [test_execution_to_pending_rerun(te1)]
    assert without_server_fields(get(family="charm").json()) == [test_execution_to_pending_rerun(te2)]
    assert get(family="image").json() == []


def test_rerun_preserves_ci_and_relevant_links(get: Get, post: Post, generator: DataGenerator):
    environment = generator.gen_environment()
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)

    expected_ci_link = "http://ci.example.com/build-123"
    initial_relevant_links_data = [
        {"label": "Bug Report", "url": "http://bug.example.com/1"},
        {"label": "Wiki", "url": "http://wiki.example.com/page"},
    ]

    test_execution = generator.gen_test_execution(
        artefact_build=artefact_build,
        environment=environment,
        ci_link=expected_ci_link,
        relevant_links=initial_relevant_links_data,
    )

    post_response = post({"test_execution_ids": [test_execution.id]})
    assert post_response.status_code == 200

    get_response = get().json()

    assert len(get_response) == 1
    retrieved_rerun = get_response[0]

    expected_rerun_data = test_execution_to_pending_rerun(test_execution)

    assert retrieved_rerun["test_execution"]["ci_link"] == expected_ci_link

    retrieved_links = retrieved_rerun["test_execution"]["relevant_links"]
    expected_links = expected_rerun_data["test_execution"]["relevant_links"]
    assert retrieved_links == expected_links


@pytest.mark.parametrize("parameter", ["environment", "environments"])
def test_get_with_environment_filter(
    get: Get, post: Post, test_execution: TestExecution, generator: DataGenerator, parameter: str
):
    te1 = test_execution
    te1.environment.name = "rpi2"

    e2 = generator.gen_environment("dawson-i")
    te2 = generator.gen_test_execution(te1.artefact_build, e2, ci_link="http://ci2.link")

    post({"test_execution_ids": [te1.id]})
    post({"test_execution_ids": [te2.id]})

    for name, expected in [
        ("rpi2", [test_execution_to_pending_rerun(te1)]),
        ("dawson-i", [test_execution_to_pending_rerun(te2)]),
        ("nonexistent", []),
    ]:
        response = get(**{parameter: name if parameter == "environment" else [name]})
        assert response.status_code == 200
        assert without_server_fields(response.json()) == expected


@pytest.mark.parametrize(
    ("names", "expected_indices"),
    [
        (["alpha", "beta"], [0, 1, 2]),
        (["alpha", "alpha"], [0, 1]),
        (["alpha", "missing"], [0, 1]),
        (["alp", "Alpha"], []),
    ],
)
def test_get_with_multiple_environments(
    get: Get, generator: DataGenerator, names: list[str], expected_indices: list[int]
):
    artefact = generator.gen_artefact()
    build = generator.gen_artefact_build(artefact)
    executions = []
    for name, architecture in [("alpha", "amd64"), ("alpha", "arm64"), ("beta", "amd64"), ("gamma", "amd64")]:
        environment = generator.gen_environment(name, architecture=architecture)
        execution = generator.gen_test_execution(build, environment)
        generator.gen_rerun_request(execution)
        executions.append(execution)

    response = get(environments=names)

    assert response.status_code == 200
    assert [r["test_execution_id"] for r in response.json()] == [executions[i].id for i in expected_indices]


@pytest.mark.parametrize("environment", ["alpha", ""])
@pytest.mark.parametrize("environments", [["alpha"], ["beta"], ["alpha", "beta"], [""]])
def test_get_rejects_both_environment_parameters(get: Get, environment: str, environments: list[str]):
    response = get(environment=environment, environments=environments)

    assert response.status_code == 422
    assert response.json()["detail"] == "environment cannot be combined with environments"


def test_get_with_build_architecture_filter(get: Get, post: Post, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab_arm64 = generator.gen_artefact_build(a, architecture="arm64")
    ab_amd64 = generator.gen_artefact_build(a, architecture="amd64")
    ab_armhf = generator.gen_artefact_build(a, architecture="armhf")

    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab_arm64, e, ci_link="http://ci1.link")
    te2 = generator.gen_test_execution(ab_amd64, e, ci_link="http://ci2.link")
    te3 = generator.gen_test_execution(ab_armhf, e, ci_link="http://ci3.link")

    post({"test_execution_ids": [te1.id, te2.id, te3.id]})

    assert without_server_fields(get(build_architecture="arm64").json()) == [test_execution_to_pending_rerun(te1)]
    assert without_server_fields(get(build_architecture="amd64").json()) == [test_execution_to_pending_rerun(te2)]
    assert without_server_fields(get(build_architecture="armhf").json()) == [test_execution_to_pending_rerun(te3)]
    assert get(build_architecture="riscv64").json() == []


def test_get_with_environment_architecture_filter(get: Get, post: Post, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)

    e_arm64 = generator.gen_environment("rpi4", architecture="arm64")
    e_amd64 = generator.gen_environment("laptop", architecture="amd64")
    e_armhf = generator.gen_environment("rpi2", architecture="armhf")

    te1 = generator.gen_test_execution(ab, e_arm64, ci_link="http://ci1.link")
    te2 = generator.gen_test_execution(ab, e_amd64, ci_link="http://ci2.link")
    te3 = generator.gen_test_execution(ab, e_armhf, ci_link="http://ci3.link")

    post({"test_execution_ids": [te1.id, te2.id, te3.id]})

    assert without_server_fields(get(environment_architecture="arm64").json()) == [test_execution_to_pending_rerun(te1)]
    assert without_server_fields(get(environment_architecture="amd64").json()) == [test_execution_to_pending_rerun(te2)]
    assert without_server_fields(get(environment_architecture="armhf").json()) == [test_execution_to_pending_rerun(te3)]


def test_get_with_combined_filters(get: Get, post: Post, generator: DataGenerator):
    # Create snap artefact with arm64 build
    snap_artefact = generator.gen_artefact("beta", family="snap")
    snap_build_arm64 = generator.gen_artefact_build(snap_artefact, architecture="arm64")

    # Create deb artefact with amd64 build
    deb_artefact = generator.gen_artefact("proposed", family="deb")
    deb_build_amd64 = generator.gen_artefact_build(deb_artefact, architecture="amd64")

    # Create environments
    env_rpi4 = generator.gen_environment("rpi4", architecture="arm64")
    env_laptop = generator.gen_environment("laptop", architecture="amd64")

    # Create test executions
    te1 = generator.gen_test_execution(snap_build_arm64, env_rpi4, ci_link="http://ci1")
    te2 = generator.gen_test_execution(deb_build_amd64, env_laptop, ci_link="http://ci2")
    te3 = generator.gen_test_execution(snap_build_arm64, env_laptop, ci_link="http://ci3")

    post({"test_execution_ids": [te1.id, te2.id, te3.id]})

    # Test combining family + build_architecture
    result = get(family="snap", build_architecture="arm64").json()
    assert len(result) == 2
    assert result[0]["test_execution_id"] in [te1.id, te3.id]
    assert result[1]["test_execution_id"] in [te1.id, te3.id]

    # Test combining family + environment
    assert without_server_fields(get(family="snap", environment="rpi4").json()) == [
        test_execution_to_pending_rerun(te1)
    ]

    # Test combining all filters
    assert without_server_fields(
        get(
            family="snap",
            build_architecture="arm64",
            environment="rpi4",
            environment_architecture="arm64",
        ).json()
    ) == [test_execution_to_pending_rerun(te1)]

    # Test filter combination with no matches
    assert (
        get(
            family="deb",
            build_architecture="arm64",
        ).json()
        == []
    )


def test_get_multiple_reruns_same_build_different_environments(get: Get, post: Post, generator: DataGenerator):
    """Test filtering when same build is tested on multiple environments"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a, architecture="arm64")

    e1 = generator.gen_environment("rpi4", architecture="arm64")
    e2 = generator.gen_environment("rpi3", architecture="arm64")
    e3 = generator.gen_environment("cm3", architecture="arm64")

    te1 = generator.gen_test_execution(ab, e1, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e2, ci_link="http://ci2")
    te3 = generator.gen_test_execution(ab, e3, ci_link="http://ci3")

    post({"test_execution_ids": [te1.id, te2.id, te3.id]})

    # All should be returned with build_architecture filter
    result = get(build_architecture="arm64").json()
    assert len(result) == 3

    # Only specific environment
    assert without_server_fields(get(environment="rpi4").json()) == [test_execution_to_pending_rerun(te1)]

    # All should be returned with environment_architecture filter
    result = get(environment_architecture="arm64").json()
    assert len(result) == 3


# ==============================================================================
# Bulk Rerun Features - Silent Mode POST
# ==============================================================================


def test_post_with_test_results_filters_requires_silent(test_client: TestClient, generator: DataGenerator):
    """Test that using test_results_filters without silent=true returns 422"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e)
    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te, status=TestResultStatus.PASSED)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            json={
                "test_results_filters": {
                    "test_cases": ["test_case_1"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "must be done silently" in response.json()["detail"]


def test_post_silent_with_test_results_filters(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test creating reruns silently with test_results_filters"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")

    # Create test results with different test cases
    tc1 = generator.gen_test_case("test_case_1")
    tc2 = generator.gen_test_case("test_case_2")
    generator.gen_test_result(tc1, te1, status=TestResultStatus.PASSED)
    generator.gen_test_result(tc2, te2, status=TestResultStatus.FAILED)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "test_cases": ["test_case_1"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    # Silent mode returns None
    assert response.json() is None

    # Verify rerun was created by querying
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] in [te1.id, te2.id]


def test_post_silent_with_multiple_test_results_filters(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test creating reruns with multiple filter criteria"""
    a = generator.gen_artefact("beta", family="snap")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te1, status=TestResultStatus.FAILED)
    generator.gen_test_result(tc, te2, status=TestResultStatus.PASSED)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "families": ["snap"],
                    "test_result_statuses": ["FAILED"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    assert response.json() is None

    # Only te1 should have rerun created (failed status)
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te1.id


def test_post_silent_with_empty_test_results_filters_returns_422(
    test_client: TestClient,
):
    """Test that empty test_results_filters returns 422"""
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_results_filters": {}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "At least one filter must be provided" in response.json()["detail"]


def test_post_silent_with_test_execution_ids(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test creating reruns silently with test_execution_ids"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_execution_ids": [te.id]},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    assert response.json() is None

    # Verify rerun was created
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te.id


def test_post_silent_with_both_filters_and_ids(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test creating reruns with both test_execution_ids and test_results_filters"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te2, status=TestResultStatus.FAILED)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_execution_ids": [te1.id],
                "test_results_filters": {
                    "test_result_statuses": ["FAILED"],
                },
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200

    # Both te1 (from ID) and te2 (from filter) should have reruns
    # But since they share composite key, only 1 rerun request exists
    reruns = get().json()
    assert len(reruns) == 1


# ==============================================================================
# Bulk Rerun Features - DELETE with Filters
# ==============================================================================


def test_delete_with_test_results_filters(test_client: TestClient, post: Post, get: Get, generator: DataGenerator):
    """Test deleting reruns with test_results_filters"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("env1")
    e2 = generator.gen_environment("env2")

    te1 = generator.gen_test_execution(ab, e1, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e2, ci_link="http://ci2")

    tc1 = generator.gen_test_case("test_case_1")
    tc2 = generator.gen_test_case("test_case_2")
    generator.gen_test_result(tc1, te1, status=TestResultStatus.FAILED)
    generator.gen_test_result(tc2, te2, status=TestResultStatus.PASSED)

    # Create reruns for both
    post({"test_execution_ids": [te1.id, te2.id]})
    assert len(get().json()) == 2

    # Delete only failed test results
    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={
                "test_results_filters": {
                    "test_result_statuses": ["FAILED"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200

    # Only te2's rerun should remain
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te2.id


def test_delete_with_empty_test_results_filters_returns_422(
    test_client: TestClient,
):
    """Test that deleting with empty test_results_filters returns 422"""
    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={"test_results_filters": {}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "At least one filter must be provided" in response.json()["detail"]


# ==============================================================================
# Permission Requirements
# ==============================================================================


def test_bulk_permission_required_for_multiple_test_execution_ids(test_client: TestClient, generator: DataGenerator):
    """Test that change_rerun_bulk permission is required for multiple IDs"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")

    # Without bulk permission should fail
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            json={"test_execution_ids": [te1.id, te2.id]},
        ),
        Permission.change_rerun,  # Only regular permission
    )

    assert response.status_code == 403


def test_bulk_permission_not_required_for_single_test_execution_id(test_client: TestClient, generator: DataGenerator):
    """Test that change_rerun_bulk permission is NOT required for single ID"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    # With only regular permission should succeed for single ID
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            json={"test_execution_ids": [te.id]},
        ),
        Permission.change_rerun,  # Only regular permission
    )

    assert response.status_code == 200


def test_bulk_permission_required_for_test_results_filters(test_client: TestClient, generator: DataGenerator):
    """Test that change_rerun_bulk permission is required for test_results_filters"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te, status=TestResultStatus.FAILED)

    # Without bulk permission should fail
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "test_result_statuses": ["FAILED"],
                }
            },
        ),
        Permission.change_rerun,  # Only regular permission
    )

    assert response.status_code == 403


def test_delete_bulk_permission_required_for_multiple_ids(
    test_client: TestClient, post: Post, generator: DataGenerator
):
    """Test that change_rerun_bulk permission is required for deleting multiple IDs"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("env1")
    e2 = generator.gen_environment("env2")
    te1 = generator.gen_test_execution(ab, e1, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e2, ci_link="http://ci2")

    # Create reruns
    post({"test_execution_ids": [te1.id, te2.id]})

    # Without bulk permission should fail
    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={"test_execution_ids": [te1.id, te2.id]},
        ),
        Permission.change_rerun,  # Only regular permission
    )

    assert response.status_code == 403


def test_delete_bulk_permission_not_required_for_single_id(
    test_client: TestClient, post: Post, get: Get, generator: DataGenerator
):
    """Test that change_rerun_bulk permission is NOT required for deleting single ID"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    # Create rerun
    post({"test_execution_ids": [te.id]})

    # With only regular permission should succeed for single ID
    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={"test_execution_ids": [te.id]},
        ),
        Permission.change_rerun,  # Only regular permission
    )

    assert response.status_code == 200
    assert len(get().json()) == 0


def test_user_team_permission_respected_for_post(
    test_client: TestClient, generator: DataGenerator, create_session_cookie: Callable[[int], str]
):
    """Test that team permissions are respected for POST and not ignored by AMR permission checks.
    If no AMR exists, but the user has the required team permissions, the request should succeed.
    """
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te_1 = generator.gen_test_execution(ab, e, ci_link="http://ci1")
    te_2 = generator.gen_test_execution(ab, e, ci_link="http://ci2")
    te_3 = generator.gen_test_execution(ab, e, ci_link="http://ci3")

    team = generator.gen_team(name="test-team", permissions=[Permission.change_rerun, Permission.change_rerun_bulk])
    user = generator.gen_user(name="user", teams=[team])
    authenticate_user(test_client, user, generator, create_session_cookie)

    response = test_client.post(
        "/v1/test-executions/reruns", headers={"X-CSRF-Token": "1"}, json={"test_execution_ids": [te_1.id]}
    )
    assert response.status_code == 200

    response = test_client.post(
        "/v1/test-executions/reruns", headers={"X-CSRF-Token": "1"}, json={"test_execution_ids": [te_2.id, te_3.id]}
    )
    assert response.status_code == 200


# ==============================================================================
# Edge Cases and Validation
# ==============================================================================


def test_post_with_empty_test_execution_ids_list(post: Post, get: Get):
    """Test that posting with empty test_execution_ids list returns 404"""
    response = post({"test_execution_ids": []})

    # Empty list is treated as not finding any test executions
    assert response.status_code == 404
    assert "Didn't find test executions" in response.json()["detail"]
    # No reruns should be created
    assert len(get().json()) == 0


def test_post_silent_with_empty_ids_does_nothing(test_client: TestClient, get: Get):
    """Test that silent mode with empty IDs gracefully does nothing"""
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_execution_ids": []},
        ),
        Permission.change_rerun,
    )

    assert response.status_code == 200
    assert response.json() is None
    assert len(get().json()) == 0


def test_post_with_filters_matching_no_results(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test that filters matching no test results does nothing"""
    a = generator.gen_artefact("beta", family="snap")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te, status=TestResultStatus.PASSED)

    # Filter for failed results when all are passed
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "test_result_statuses": ["FAILED"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    # Should not create any reruns
    assert len(get().json()) == 0


def test_post_filters_by_artefact_name(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test filtering reruns by artefact name"""
    a1 = generator.gen_artefact("beta", name="firefox")
    a2 = generator.gen_artefact("beta", name="chrome")
    ab1 = generator.gen_artefact_build(a1)
    ab2 = generator.gen_artefact_build(a2)
    e = generator.gen_environment("test-env")

    te1 = generator.gen_test_execution(ab1, e, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab2, e, ci_link="http://ci2")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te1, status=TestResultStatus.FAILED)
    generator.gen_test_result(tc, te2, status=TestResultStatus.FAILED)

    # Filter only for firefox artefact
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "artefacts": ["firefox"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200

    # Only te1 should have rerun created
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["artefact"]["name"] == "firefox"


def test_post_filters_by_environment_name(test_client: TestClient, get: Get, generator: DataGenerator):
    """Test filtering reruns by environment name"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("rpi4")
    e2 = generator.gen_environment("laptop")

    te1 = generator.gen_test_execution(ab, e1, ci_link="http://ci1")
    te2 = generator.gen_test_execution(ab, e2, ci_link="http://ci2")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te1, status=TestResultStatus.FAILED)
    generator.gen_test_result(tc, te2, status=TestResultStatus.FAILED)

    # Filter only for rpi4 environment
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={
                "test_results_filters": {
                    "environments": ["rpi4"],
                }
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200

    # Only te1 should have rerun created
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution"]["environment"]["name"] == "rpi4"


def test_delete_with_empty_ids_does_nothing(post: Post, get: Get, delete: Delete, generator: DataGenerator):
    """Test that deleting with empty IDs does nothing"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    # Create a rerun
    post({"test_execution_ids": [te.id]})
    assert len(get().json()) == 1

    # Delete with empty list should do nothing
    response = delete({"test_execution_ids": []})

    assert response.status_code == 200
    # Rerun should still exist
    assert len(get().json()) == 1


def test_post_non_silent_with_single_id_and_filters_fails(test_client: TestClient, generator: DataGenerator):
    """Test that non-silent mode fails even with single ID if filters are provided"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e, ci_link="http://ci1")

    tc = generator.gen_test_case("test_case_1")
    generator.gen_test_result(tc, te, status=TestResultStatus.FAILED)

    # Non-silent mode should fail with test_results_filters even with single ID
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            json={
                "test_execution_ids": [te.id],
                "test_results_filters": {
                    "test_result_statuses": ["FAILED"],
                },
            },
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "must be done silently" in response.json()["detail"]


class TestRerunAMRPermissions:
    """Test AMR-based permission checking for rerun operations"""

    def _create_user_in_team(self, generator: DataGenerator, team: Team, name: str = "alice") -> User:
        user = generator.gen_user(name=name)
        user.teams = [team]
        user.is_admin = False
        generator._add_object(user)
        return user

    def _create_amr_with_defaults(
        self,
        generator: DataGenerator,
        teams: list[Team],
        grant_permissions: list[Permission],
        family: str = "snap",
        stage: str = "stable",
    ) -> ArtefactMatchingRule:
        return generator.gen_artefact_matching_rule(
            family=family,
            stage=stage,
            teams=teams,
            grant_permissions=grant_permissions,
        )

    def _create_test_execution_for_artefact(
        self, generator: DataGenerator, artefact: Artefact, environment: Environment | None = None
    ) -> TestExecution:
        build = generator.gen_artefact_build(artefact=artefact)
        if environment is None:
            environment = generator.gen_environment("test-env")
        return generator.gen_test_execution(artefact_build=build, environment=environment)

    def test_create_rerun_with_amr_permission(
        self,
        test_client: TestClient,
        generator: DataGenerator,
    ):
        """User with matching AMR permission should be able to create rerun"""

        # Create team and AMR
        team = generator.gen_team(name="snap-team")
        self._create_amr_with_defaults(generator, teams=[team], grant_permissions=[Permission.change_rerun])
        user = self._create_user_in_team(generator, team)

        # Create test execution with matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # Mock user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]

    def test_create_rerun_without_amr_permission(self, test_client: TestClient, generator: DataGenerator):
        """User without matching AMR should be denied"""

        # Create two teams
        team_a = generator.gen_team(name="team-a")
        team_b = generator.gen_team(name="team-b")

        self._create_amr_with_defaults(generator, teams=[team_a], grant_permissions=[Permission.change_rerun])

        user = self._create_user_in_team(generator, team_b, name="bob")

        # Create matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # Mock the user
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_create_rerun_no_matching_amr(self, test_client: TestClient, generator: DataGenerator):
        """User's team has AMR, but for different artefact should be denied"""
        # Create team and AMR for stable stage
        team = generator.gen_team(name="snap-team")
        self._create_amr_with_defaults(
            generator,
            teams=[team],
            grant_permissions=[Permission.change_rerun],
        )
        user = self._create_user_in_team(generator, team, name="charlie")

        # Create artefact that doesn't match (different stage)
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="beta",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # Mock the user
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_delete_rerun_with_amr_permission(self, test_client: TestClient, generator: DataGenerator):
        """User with matching AMR permission should be able to delete rerun"""

        # Create team and AMR
        team = generator.gen_team(name="snap-team")
        self._create_amr_with_defaults(generator, teams=[team], grant_permissions=[Permission.change_rerun])

        user = self._create_user_in_team(generator, team)

        # Create test execution with matching artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # First, create the rerun
        app.dependency_overrides[get_current_user] = lambda: user
        try:
            create_response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            assert create_response.status_code == 200

            # Now delete it
            delete_response = test_client.request(
                "DELETE",
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            assert delete_response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]

    def test_create_rerun_multiple_artefacts_all_authorized(self, test_client: TestClient, generator: DataGenerator):
        """User authorized for all artefacts should succeed with multiple IDs"""

        # Create team and AMR for snap family
        team = generator.gen_team(name="snap-team")
        self._create_amr_with_defaults(generator, teams=[team], grant_permissions=[Permission.change_rerun])

        user = self._create_user_in_team(generator, team)

        # Create app with bulk permission for bulk operations
        application = generator.gen_application(
            name="test-app",
            permissions=[Permission.change_rerun_bulk],
        )

        # Create multiple test executions with matching artefacts
        test_execution_ids = []
        environment = generator.gen_environment("test-env")
        for i in range(3):
            artefact = generator.gen_artefact(
                name=f"test-snap-{i}",
                family="snap",
                stage="stable",
            )
            test_execution = self._create_test_execution_for_artefact(generator, artefact, environment)
            test_execution_ids.append(test_execution.id)

        # Mock user and app injection
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_current_application] = lambda: application

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": test_execution_ids},
            )
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]
            del app.dependency_overrides[get_current_application]

    def test_create_rerun_multiple_artefacts_partial_authorized(
        self, test_client: TestClient, generator: DataGenerator
    ):
        """User authorized for some artefacts should fail entire operation"""

        # Create team with bulk permission globally, but AMR only for snap
        team = generator.gen_team(name="snap-team", permissions=[Permission.change_rerun_bulk])
        self._create_amr_with_defaults(
            generator, teams=[team], grant_permissions=[Permission.change_rerun, Permission.change_rerun_bulk]
        )

        user = self._create_user_in_team(generator, team)

        # Create one snap (authorized) and one deb (unauthorized)
        environment = generator.gen_environment("test-env")
        snap_artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        snap_te = self._create_test_execution_for_artefact(generator, snap_artefact, environment)

        deb_artefact = generator.gen_artefact(
            name="test-deb",
            family="deb",
            stage="proposed",
        )
        deb_te = self._create_test_execution_for_artefact(generator, deb_artefact, environment)

        # Mock user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            # Should fail because of all-or-nothing semantics
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [snap_te.id, deb_te.id]},
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_create_rerun_bulk_filter_with_amr_permission(self, test_client: TestClient, generator: DataGenerator):
        """User authorized for all filtered results should succeed"""

        # Create team and AMR for snap family
        team = generator.gen_team(name="snap-team")
        self._create_amr_with_defaults(generator, teams=[team], grant_permissions=[Permission.change_rerun])

        user = self._create_user_in_team(generator, team)

        # Create app with bulk permission
        application = generator.gen_application(
            name="test-app",
            permissions=[Permission.change_rerun_bulk],
        )

        # Create test execution with matching artefact and failed result
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        tc = generator.gen_test_case("test_case_1")
        generator.gen_test_result(tc, test_execution, status=TestResultStatus.FAILED)

        # Mock user and app injection
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_current_application] = lambda: application

        try:
            response = test_client.post(
                reruns_url,
                params={"silent": True},
                json={
                    "test_results_filters": {
                        "test_result_statuses": ["FAILED"],
                    }
                },
            )
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]
            del app.dependency_overrides[get_current_application]

    def test_create_rerun_bulk_filter_without_amr_permission(self, test_client: TestClient, generator: DataGenerator):
        """User without permission for filtered artefacts should be denied"""

        # Create team with bulk permission globally, but AMR only for snap
        # This allows the bulk permission check to pass, validating that 403 is due to AMR mismatch
        team = generator.gen_team(name="snap-team", permissions=[Permission.change_rerun_bulk])
        self._create_amr_with_defaults(
            generator, teams=[team], grant_permissions=[Permission.change_rerun, Permission.change_rerun_bulk]
        )

        user = self._create_user_in_team(generator, team)

        # Create test execution with unmatched artefact (deb) and failed result
        artefact = generator.gen_artefact(
            name="test-deb",
            family="deb",
            stage="proposed",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        tc = generator.gen_test_case("test_case_1")
        generator.gen_test_result(tc, test_execution, status=TestResultStatus.FAILED)

        # Mock user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.post(
                reruns_url,
                params={"silent": True},
                json={
                    "test_results_filters": {
                        "test_result_statuses": ["FAILED"],
                    }
                },
            )
            assert response.status_code == 403
        finally:
            del app.dependency_overrides[get_current_user]

    def test_admin_user_bypasses_amr_checks(self, test_client: TestClient, generator: DataGenerator):
        """Admin user should bypass AMR checks"""

        # Create admin user with no teams or AMR
        user = generator.gen_user(name="admin")
        user.teams = []
        user.is_admin = True
        generator._add_object(user)

        # Create test execution with any artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # Mock user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            # Admin should succeed even without AMR
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]

    def test_app_permission_bypasses_amr_checks(self, test_client: TestClient, generator: DataGenerator):
        """App with change_rerun permission should bypass AMR checks"""

        # Create app with permission
        application = generator.gen_application(
            name="test-app",
            permissions=[Permission.change_rerun],
        )

        # Create test execution with any artefact
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        # Mock app injection (no user)
        app.dependency_overrides[get_current_user] = lambda: None
        app.dependency_overrides[get_current_application] = lambda: application

        try:
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": [test_execution.id]},
            )
            # App should succeed even without matching AMR
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]
            del app.dependency_overrides[get_current_application]

    def test_empty_test_execution_ids_list(self, test_client: TestClient, generator: DataGenerator):
        """Empty test_execution_ids should return 404"""

        # Create user with no teams or AMR
        user = generator.gen_user(name="alice")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)

        # Mock user injection
        app.dependency_overrides[get_current_user] = lambda: user

        try:
            # Empty list should return 404 (no test executions found)
            response = test_client.post(
                reruns_url,
                json={"test_execution_ids": []},
            )
            assert response.status_code == 404
        finally:
            del app.dependency_overrides[get_current_user]

    def test_no_matching_test_executions_in_filter(self, test_client: TestClient, generator: DataGenerator):
        """Filter that matches no test executions should succeed silently"""

        # Create user with no teams or AMR
        user = generator.gen_user(name="alice")
        user.teams = []
        user.is_admin = False
        generator._add_object(user)

        # Create app with bulk permission (required for filter operations)
        application = generator.gen_application(
            name="test-app",
            permissions=[Permission.change_rerun_bulk],
        )

        # Create test execution but it won't match our filter
        artefact = generator.gen_artefact(
            name="test-snap",
            family="snap",
            stage="stable",
        )
        test_execution = self._create_test_execution_for_artefact(generator, artefact)

        tc = generator.gen_test_case("test_case_1")
        generator.gen_test_result(tc, test_execution, status=TestResultStatus.PASSED)

        # Mock user and app injection
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_current_application] = lambda: application

        try:
            # Filter for FAILED status (none exist) - in silent mode should succeed
            response = test_client.post(
                reruns_url,
                params={"silent": True},
                json={
                    "test_results_filters": {
                        "test_result_statuses": ["FAILED"],
                    }
                },
            )
            # Should succeed because silent=True and no AMR check needed when filter matches nothing
            assert response.status_code == 200
        finally:
            del app.dependency_overrides[get_current_user]
            del app.dependency_overrides[get_current_application]


# ==============================================================================
# Priority Tests
# ==============================================================================


def test_post_default_priority_is_zero(post: Post, get: Get, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id]})
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 0


def test_post_custom_priority_is_returned(post: Post, get: Get, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id], "priority": 5})
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 5


def test_post_negative_priority_is_returned(post: Post, get: Get, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id], "priority": -3})
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == -3


def test_get_sorted_by_priority_descending(post: Post, get: Get, generator: DataGenerator):
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("e1")
    e2 = generator.gen_environment("e2")
    e3 = generator.gen_environment("e3")
    te1 = generator.gen_test_execution(ab, e1)
    te2 = generator.gen_test_execution(ab, e2)
    te3 = generator.gen_test_execution(ab, e3)

    post({"test_execution_ids": [te1.id], "priority": 0})
    post({"test_execution_ids": [te2.id], "priority": 10})
    post({"test_execution_ids": [te3.id], "priority": -1})

    reruns = get().json()
    priorities = [r["priority"] for r in reruns]
    assert priorities == [10, 0, -1]


def test_get_fifo_within_same_priority(get: Get, generator: DataGenerator):
    """Within same priority, older reruns should come first."""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e1 = generator.gen_environment("env-fifo-1")
    e2 = generator.gen_environment("env-fifo-2")
    te1 = generator.gen_test_execution(ab, e1)
    te2 = generator.gen_test_execution(ab, e2)

    rr1 = generator.gen_rerun_request(te1, priority=1)
    rr2 = generator.gen_rerun_request(te2, priority=1)

    reruns = get().json()
    te_ids = [r["test_execution_id"] for r in reruns]
    # te1's rerun was created first, so it should appear first
    assert te_ids.index(te1.id) < te_ids.index(te2.id)
    assert rr1.priority == rr2.priority == 1


@pytest.mark.parametrize(
    ("names", "expected_names"),
    [
        (["alpha"], ["alpha"]),
        (["alpha", "beta"], ["alpha", "beta"]),
        (["alpha", "alpha"], ["alpha"]),
        (["alpha", "missing"], ["alpha"]),
        (["missing"], []),
        (["alp"], []),
        (["Alpha"], []),
        ([" alpha"], []),
    ],
)
def test_get_filters_by_exact_artefact_names(
    get: Get, generator: DataGenerator, names: list[str], expected_names: list[str]
):
    environment = generator.gen_environment()
    executions: list[TestExecution] = []
    for name in ["alpha", "beta", "gamma"]:
        artefact = generator.gen_artefact(name=name)
        build = generator.gen_artefact_build(artefact)
        execution = generator.gen_test_execution(build, environment)
        generator.gen_rerun_request(execution)
        executions.append(execution)

    response = get(artefacts=names)

    assert response.status_code == 200
    assert [r["test_execution_id"] for r in response.json()] == [
        execution.id for execution in executions if execution.artefact_build.artefact.name in expected_names
    ]


def test_get_artefact_name_matches_multiple_versions_and_builds(get: Get, generator: DataGenerator):
    environment = generator.gen_environment()
    executions: list[TestExecution] = []
    for version in ["1", "2"]:
        artefact = generator.gen_artefact(name="alpha", version=version)
        for architecture in ["amd64", "arm64"]:
            build = generator.gen_artefact_build(artefact, architecture=architecture)
            execution = generator.gen_test_execution(build, environment)
            generator.gen_rerun_request(execution)
            executions.append(execution)

    response = get(artefacts=["alpha"])

    assert response.status_code == 200
    assert [r["test_execution_id"] for r in response.json()] == [execution.id for execution in executions]


@pytest.mark.parametrize(
    ("params", "expected_priorities"),
    [
        ({}, [1000000, 20, 10, 0, -10, -1000000]),
        ({"priorities": [0]}, [0]),
        ({"priorities": [-10]}, [-10]),
        ({"priorities": [0, 10, 20]}, [20, 10, 0]),
        ({"priorities": [10, 10]}, [10]),
        ({"priorities": [1]}, []),
        ({"priorities": [-1000000, 1000000]}, [1000000, -1000000]),
        ({"priority_min": 0}, [1000000, 20, 10, 0]),
        ({"priority_max": 0}, [0, -10, -1000000]),
        ({"priority_min": 0, "priority_max": 20}, [20, 10, 0]),
        ({"priority_min": 10, "priority_max": 10}, [10]),
        ({"priority_min": -1000000, "priority_max": 1000000}, [1000000, 20, 10, 0, -10, -1000000]),
        ({"priority_min": 1, "priority_max": 9}, []),
    ],
)
def test_get_filters_by_rerun_priority(
    get: Get, generator: DataGenerator, params: dict[str, int | list[int]], expected_priorities: list[int]
):
    artefact = generator.gen_artefact()
    build = generator.gen_artefact_build(artefact)
    for priority in [-1000000, -10, 0, 10, 20, 1000000]:
        environment = generator.gen_environment(name=f"priority-{priority}")
        execution = generator.gen_test_execution(build, environment)
        generator.gen_rerun_request(execution, priority=priority)

    response = get(**params)

    assert response.status_code == 200
    assert [r["priority"] for r in response.json()] == expected_priorities


@pytest.mark.parametrize(
    "params",
    [
        {"priorities": [0], "priority_min": 0},
        {"priorities": [0], "priority_max": 0},
        {"priorities": [0, 10], "priority_min": 0, "priority_max": 10},
        {"priority_min": 10, "priority_max": 0},
    ],
)
def test_get_rejects_incompatible_priority_filters(get: Get, params: dict[str, int | list[int]]):
    response = get(**params)

    assert response.status_code == 422
    assert "priority" in response.json()["detail"]


@pytest.mark.parametrize(
    "params",
    [
        {"artefacts": [""]},
        {"artefacts": ["alpha", ""]},
        *[
            {key: value}
            for key in ["priorities", "priority_min", "priority_max"]
            for value in ["", "invalid", "1.5", "-1000001", "1000001"]
        ],
        {"priorities": ["0", "1000001"]},
        {"priorities": ["0", "invalid"]},
    ],
)
def test_get_rejects_invalid_filter_values(test_client: TestClient, params: dict[str, str | list[str]]):
    response = make_authenticated_request(
        lambda: test_client.get(reruns_url, params=params),
        Permission.view_rerun,
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][0] == "query"


@pytest.mark.parametrize("priority_filters", [{"priorities": [10]}, {"priority_min": 0, "priority_max": 10}])
def test_get_combines_new_and_existing_filters(
    get: Get, generator: DataGenerator, priority_filters: dict[str, int | list[int]]
):
    selected_artefact = generator.gen_artefact(name="alpha")
    other_artefact = generator.gen_artefact(name="beta")
    other_family = generator.gen_artefact(name="alpha", family=FamilyName.charm)
    selected_build = generator.gen_artefact_build(selected_artefact, architecture="arm64")
    other_build = generator.gen_artefact_build(selected_artefact, architecture="amd64")
    selected_environment = generator.gen_environment("selected", architecture="arm64")
    other_environment = generator.gen_environment("other", architecture="arm64")
    other_environment_arch = generator.gen_environment("selected", architecture="amd64")
    executions: list[TestExecution] = []
    for build, environment, priority in [
        (selected_build, selected_environment, 10),
        (selected_build, selected_environment, 20),
        (generator.gen_artefact_build(other_artefact), selected_environment, 10),
        (generator.gen_artefact_build(other_family, architecture="arm64"), selected_environment, 10),
        (other_build, selected_environment, 10),
        (selected_build, other_environment, 10),
        (selected_build, other_environment_arch, 10),
    ]:
        execution = generator.gen_test_execution(build, environment, test_plan=f"plan-{len(executions)}")
        generator.gen_rerun_request(execution, priority=priority)
        executions.append(execution)

    response = get(
        artefacts=["alpha"],
        family=selected_artefact.family,
        environments=["selected", "missing"],
        environment_architecture="arm64",
        build_architecture="arm64",
        **priority_filters,
    )

    assert response.status_code == 200
    assert [r["test_execution_id"] for r in response.json()] == [executions[0].id]


@pytest.mark.parametrize(
    ("names", "priorities"),
    [(["alpha"], [0, 10, 100]), (["alpha", "other"], [0, 10])],
)
def test_get_filters_before_limit_and_preserves_order(
    get: Get, generator: DataGenerator, names: list[str], priorities: list[int]
):
    environment = generator.gen_environment()
    executions: list[TestExecution] = []
    for name, priority in [("other", 100), ("alpha", 0), ("alpha", 10), ("alpha", 10), ("alpha", 10)]:
        artefact = generator.gen_artefact(name=name, version=str(len(executions)))
        build = generator.gen_artefact_build(artefact)
        execution = generator.gen_test_execution(build, environment)
        rerun = generator.gen_rerun_request(execution, priority=priority)
        if priority == 10:
            rerun.created_at = datetime(2025 if len(executions) == 4 else 2026, 1, 1)
        executions.append(execution)
    generator.db_session.flush()

    response = get(artefacts=names, priorities=priorities, limit=3)

    assert response.status_code == 200
    assert [r["test_execution_id"] for r in response.json()] == [
        executions[4].id,
        executions[2].id,
        executions[3].id,
    ]
    assert get(artefacts=["alpha"], priority_min=0, limit=0).json() == []


def test_post_without_priority_does_not_change_existing_priority(post: Post, get: Get, test_execution: TestExecution):
    """Posting without a priority should not overwrite an existing rerun's priority."""
    post({"test_execution_ids": [test_execution.id], "priority": 7})
    post({"test_execution_ids": [test_execution.id]})  # no priority supplied

    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 7


def test_silent_post_without_priority_does_not_change_existing_priority(
    test_client: TestClient, get: Get, generator: DataGenerator
):
    """Silent post without priority should not overwrite an existing rerun's priority."""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("silent-no-priority-env")
    te = generator.gen_test_execution(ab, e)

    make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_execution_ids": [te.id], "priority": 3},
        ),
        Permission.change_rerun,
    )
    make_authenticated_request(
        lambda: test_client.post(reruns_url, params={"silent": True}, json={"test_execution_ids": [te.id]}),
        Permission.change_rerun,
    )

    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 3


def test_post_updates_priority_if_rerun_already_exists(post: Post, get: Get, test_execution: TestExecution):
    """Re-posting a rerun with a different priority should update the priority."""
    post({"test_execution_ids": [test_execution.id], "priority": 1})
    post({"test_execution_ids": [test_execution.id], "priority": 5})

    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 5


def test_silent_post_updates_priority_if_rerun_already_exists(
    test_client: TestClient, get: Get, generator: DataGenerator
):
    """Silent post with a different priority should update an existing rerun's priority."""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("silent-update-env")
    te = generator.gen_test_execution(ab, e)

    make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_execution_ids": [te.id], "priority": 2},
        ),
        Permission.change_rerun,
    )
    make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_execution_ids": [te.id], "priority": 9},
        ),
        Permission.change_rerun,
    )

    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["priority"] == 9


# ==============================================================================
# test_executions_filters
# ==============================================================================


def test_post_with_test_executions_filters_requires_silent(test_client: TestClient, generator: DataGenerator):
    """test_executions_filters without silent=True returns 422"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    generator.gen_test_execution(ab, e)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            json={"test_executions_filters": {"artefacts": [a.name]}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "must be done silently" in response.json()["detail"]


def test_post_silent_with_test_executions_filters_on_not_started_execution(
    test_client: TestClient, get: Get, generator: DataGenerator
):
    """Can create reruns for NOT_STARTED executions (no test results) via test_executions_filters"""
    a = generator.gen_artefact("beta", family="snap")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    te = generator.gen_test_execution(ab, e)
    # Deliberately do NOT create any test results — te remains NOT_STARTED

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_executions_filters": {"artefacts": [a.name]}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    assert response.json() is None

    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te.id


def test_post_silent_with_test_executions_filters_matches_by_family(
    test_client: TestClient, get: Get, generator: DataGenerator
):
    """test_executions_filters with families filter only matches matching artefacts"""
    a_snap = generator.gen_artefact("beta", family="snap")
    a_deb = generator.gen_artefact("beta", family="deb")
    ab_snap = generator.gen_artefact_build(a_snap)
    ab_deb = generator.gen_artefact_build(a_deb)
    e = generator.gen_environment("test-env")
    te_snap = generator.gen_test_execution(ab_snap, e)
    generator.gen_test_execution(ab_deb, e)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_executions_filters": {"families": ["snap"]}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te_snap.id


def test_post_silent_with_empty_test_executions_filters_returns_422(test_client: TestClient):
    """Empty test_executions_filters (no filter criteria) returns 422"""
    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_executions_filters": {}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "At least one filter must be provided" in response.json()["detail"]


def test_delete_with_test_executions_filters(test_client: TestClient, post: Post, get: Get, generator: DataGenerator):
    """Can delete reruns using test_executions_filters"""
    a1 = generator.gen_artefact("beta", name="snap-a")
    a2 = generator.gen_artefact("beta", name="snap-b")
    ab1 = generator.gen_artefact_build(a1)
    ab2 = generator.gen_artefact_build(a2)
    e = generator.gen_environment("test-env")
    te1 = generator.gen_test_execution(ab1, e)
    te2 = generator.gen_test_execution(ab2, e)

    post({"test_execution_ids": [te1.id, te2.id]})
    assert len(get().json()) == 2

    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={"test_executions_filters": {"artefacts": ["snap-a"]}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    reruns = get().json()
    assert len(reruns) == 1
    assert reruns[0]["test_execution_id"] == te2.id


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize("selected_indices", [(0,), (0, 1), ()])
@pytest.mark.parametrize("filter_name", ["test_executions_filters", "test_results_filters"])
def test_reruns_filter_by_exact_artefact_ids(
    test_client: TestClient,
    get: Get,
    generator: DataGenerator,
    method: str,
    selected_indices: tuple[int, ...],
    filter_name: str,
):
    environment = generator.gen_environment()
    test_case = generator.gen_test_case()
    artefacts = [
        generator.gen_artefact(track="1"),
        generator.gen_artefact(track="1", branch="testing"),
        generator.gen_artefact(track="2"),
    ]
    executions = []
    for artefact in artefacts:
        for architecture in ["amd64", "arm64"]:
            build = generator.gen_artefact_build(artefact, architecture=architecture)
            previous_execution = generator.gen_test_execution(build, environment)
            execution = generator.gen_test_execution(build, environment)
            generator.gen_test_result(test_case, previous_execution)
            generator.gen_test_result(test_case, execution)
            if method == "DELETE":
                generator.gen_rerun_request(execution)
            executions.append(execution)
    selected_ids = {artefacts[index].id for index in selected_indices}

    response = make_authenticated_request(
        lambda: test_client.request(
            method,
            reruns_url,
            params={"silent": True} if method == "POST" else {},
            json={filter_name: {"artefact_ids": sorted(selected_ids) or [99999999]}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 200
    matching_builds = {
        execution.artefact_build_id for execution in executions if execution.artefact_build.artefact_id in selected_ids
    }
    all_builds = {execution.artefact_build_id for execution in executions}
    expected_builds = matching_builds if method == "POST" else all_builds - matching_builds
    assert {rerun["artefact_build"]["id"] for rerun in get().json()} == expected_builds


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize("filter_name", ["test_executions_filters", "test_results_filters"])
def test_empty_artefact_ids_filter_is_rejected(test_client: TestClient, method: str, filter_name: str):
    response = make_authenticated_request(
        lambda: test_client.request(
            method,
            reruns_url,
            params={"silent": True} if method == "POST" else {},
            json={filter_name: {"artefact_ids": []}},
        ),
        Permission.change_rerun,
        Permission.change_rerun_bulk,
    )

    assert response.status_code == 422
    assert "At least one filter must be provided" in response.json()["detail"]


@pytest.mark.parametrize("filter_name", ["test_executions_filters", "test_results_filters"])
def test_artefact_ids_filter_requires_bulk_permission(
    test_client: TestClient, test_execution: TestExecution, filter_name: str
):
    response = make_authenticated_request(
        lambda: test_client.request(
            "DELETE",
            reruns_url,
            json={filter_name: {"artefact_ids": [test_execution.artefact_build.artefact_id]}},
        ),
        Permission.change_rerun,
    )

    assert response.status_code == 403


def test_bulk_permission_required_for_test_executions_filters(test_client: TestClient, generator: DataGenerator):
    """change_rerun_bulk is required when using test_executions_filters"""
    a = generator.gen_artefact("beta")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("test-env")
    generator.gen_test_execution(ab, e)

    response = make_authenticated_request(
        lambda: test_client.post(
            reruns_url,
            params={"silent": True},
            json={"test_executions_filters": {"artefacts": [a.name]}},
        ),
        Permission.change_rerun,  # Only regular permission, no bulk
    )

    assert response.status_code == 403


def test_post_priority_above_max_is_rejected(test_client: TestClient, test_execution: TestExecution):
    with override_permissions(Permission.change_rerun):
        response = test_client.post(
            reruns_url,
            json={"test_execution_ids": [test_execution.id], "priority": 1_000_001},
        )
    assert response.status_code == 422


def test_post_priority_below_min_is_rejected(test_client: TestClient, test_execution: TestExecution):
    with override_permissions(Permission.change_rerun):
        response = test_client.post(
            reruns_url,
            json={"test_execution_ids": [test_execution.id], "priority": -1_000_001},
        )
    assert response.status_code == 422


def test_post_priority_at_max_is_accepted(post: Post, get: Get, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id], "priority": 1_000_000})
    assert get().json()[0]["priority"] == 1_000_000


def test_post_priority_at_min_is_accepted(post: Post, get: Get, test_execution: TestExecution):
    post({"test_execution_ids": [test_execution.id], "priority": -1_000_000})
    assert get().json()[0]["priority"] == -1_000_000


# ==============================================================================
# GET /v1/test-executions/reruns/details
# ==============================================================================

details_url = "/v1/test-executions/reruns/details"


def _get_details(test_client: TestClient, **params: Any) -> Response:  # noqa: ANN401
    return make_authenticated_request(
        lambda: test_client.get(details_url, params=params),
        Permission.view_rerun,
    )


def test_details_groups_counts_by_priority_and_defaults_to_highest(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact("beta", family="charm")
    ab = generator.gen_artefact_build(a)
    # Distinct environments so each rerun is its own (test_plan, build, environment) group.
    for i, priority in enumerate([5, 5, 0, -3]):
        e = generator.gen_environment(f"charm-env-{i}")
        te = generator.gen_test_execution(ab, e)
        generator.gen_rerun_request(te, priority=priority)

    body = _get_details(test_client, family="charm").json()

    assert body["priority_summaries"] == [
        {"priority": -3, "count": 1},
        {"priority": 0, "count": 1},
        {"priority": 5, "count": 2},
    ]
    assert body["count"] == 4
    assert body["selected_priority"] == 5
    assert body["selected_count"] == 2
    assert {r["priority"] for r in body["reruns"]} == {5}


def test_details_selected_priority_returns_fields_and_paginates(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact("beta", family="charm")
    ab = generator.gen_artefact_build(a)
    total = 55
    for i in range(total):
        e = generator.gen_environment(f"page-env-{i}", architecture="arm64")
        te = generator.gen_test_execution(ab, e, test_plan="page-plan")
        generator.gen_rerun_request(te, priority=7)

    first = _get_details(test_client, family="charm", priority=7).json()
    assert first["selected_priority"] == 7
    assert first["count"] == total
    assert first["limit"] == 50
    assert first["offset"] == 0
    assert len(first["reruns"]) == 50

    row = first["reruns"][0]
    assert set(row.keys()) == {
        "test_plan_name",
        "created_at",
        "priority",
        "architecture",
        "environment_name",
    }
    assert row["test_plan_name"] == "page-plan"
    assert row["priority"] == 7
    assert row["architecture"] == "arm64"
    assert row["environment_name"].startswith("page-env-")

    second = _get_details(test_client, family="charm", priority=7, offset=50).json()
    assert second["offset"] == 50
    assert len(second["reruns"]) == total - 50


def test_details_filters_by_family_and_is_empty_when_none_exist(test_client: TestClient, generator: DataGenerator):
    charm = generator.gen_artefact("beta", family="charm")
    snap = generator.gen_artefact("beta", family="snap")
    e = generator.gen_environment("family-env")
    for artefact in (charm, snap):
        ab = generator.gen_artefact_build(artefact)
        te = generator.gen_test_execution(ab, e)
        generator.gen_rerun_request(te, priority=1)

    charm_body = _get_details(test_client, family="charm").json()
    assert charm_body["count"] == 1
    assert [s["priority"] for s in charm_body["priority_summaries"]] == [1]

    deb_body = _get_details(test_client, family="deb").json()
    assert deb_body["priority_summaries"] == []
    assert deb_body["selected_priority"] is None
    assert deb_body["count"] == 0
    assert deb_body["reruns"] == []


def test_details_rejects_priority_with_no_reruns(test_client: TestClient, generator: DataGenerator):
    a = generator.gen_artefact("beta", family="charm")
    ab = generator.gen_artefact_build(a)
    e = generator.gen_environment("unavailable-priority-env")
    te = generator.gen_test_execution(ab, e)
    generator.gen_rerun_request(te, priority=5)

    response = _get_details(test_client, family="charm", priority=1)
    assert response.status_code == 422


def test_details_rejects_out_of_range_priority_and_limit(test_client: TestClient):
    with override_permissions(Permission.view_rerun):
        assert test_client.get(details_url, params={"family": "charm", "priority": 1_000_001}).status_code == 422
        assert test_client.get(details_url, params={"family": "charm", "limit": 51}).status_code == 422


def test_details_requires_view_rerun_permission(test_client: TestClient):
    # Unauthenticated request is rejected.
    assert test_client.get(details_url, params={"family": "charm"}).status_code == 403

    # Authenticated without view_rerun is rejected.
    with override_permissions(Permission.view_test):
        assert test_client.get(details_url, params={"family": "charm"}).status_code == 403

    # view_rerun grants access.
    with override_permissions(Permission.view_rerun):
        assert test_client.get(details_url, params={"family": "charm"}).status_code == 200


@pytest.mark.parametrize("family", ["unregistered", ""])
def test_get_reruns_unknown_family(
    test_client: TestClient, generator: DataGenerator, test_execution: TestExecution, family: str
):
    generator.gen_rerun_request(test_execution)

    response = make_authenticated_request(
        lambda: test_client.get(reruns_url, params={"family": family}),
        Permission.view_rerun,
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("family", ["unregistered", ""])
@pytest.mark.parametrize("priority", [None, 5])
def test_details_unknown_family(
    test_client: TestClient,
    generator: DataGenerator,
    test_execution: TestExecution,
    family: str,
    priority: int | None,
):
    generator.gen_rerun_request(test_execution, priority=5)
    params: dict[str, str | int] = {"family": family}
    if priority is not None:
        params["priority"] = priority

    response = _get_details(test_client, **params)

    assert response.status_code == 200
    assert response.json() == {
        "priority_summaries": [],
        "selected_priority": None,
        "count": 0,
        "selected_count": 0,
        "limit": 50,
        "offset": 0,
        "reruns": [],
    }
