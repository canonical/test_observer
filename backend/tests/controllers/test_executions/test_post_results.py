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

from functools import partial

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from test_observer.common.enums import Permission
from test_observer.data_access.models import TestCase, TestExecution, TestResult
from tests.asserts import assert_fails_validation
from tests.conftest import make_authenticated_request
from tests.data_generator import DataGenerator

maximum_result = {
    "name": "camera detect",
    "status": "PASSED",
    "template_id": "template",
    "category": "camera",
    "comment": "No comment",
    "io_log": "test io log",
}

minimum_result = {"name": "test", "status": "FAILED"}


def _assert_results(request: list[dict[str, str]], results: list[TestResult]) -> None:
    assert len(request) == len(results)
    for submitted, expected in zip(request, results, strict=True):
        assert expected.test_case.name == submitted["name"]
        assert expected.status == submitted["status"]
        assert expected.test_case.template_id == submitted.get("template_id", "")
        assert expected.test_case.category == submitted.get("category", "")
        assert expected.comment == submitted.get("comment", "")
        assert expected.io_log == submitted.get("io_log", "")


def test_missing_test_execution(test_client: TestClient):
    response = make_authenticated_request(
        lambda: test_client.post("/v1/test-executions/1/test-results", json=[]),
        Permission.change_test,
    )
    assert response.status_code == 404


def test_one_full_test_result(test_client: TestClient, test_execution: TestExecution):
    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[maximum_result],
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    _assert_results([maximum_result], test_execution.test_results)


def test_one_minimum_result(test_client: TestClient, test_execution: TestExecution):
    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[minimum_result],
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    _assert_results([minimum_result], test_execution.test_results)


def test_existing_test_case_category_and_template_id_are_updated(
    test_client: TestClient,
    test_execution: TestExecution,
    generator: DataGenerator,
):
    # First submission creates the TestCase with a blank/stale category and template_id
    stale_result = {**minimum_result, "template_id": "", "category": ""}
    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[stale_result],
        ),
        Permission.change_test,
    )
    assert response.status_code == 200
    _assert_results([stale_result], test_execution.test_results)

    # A later submission for the same test case name with corrected values
    # should update the existing TestCase rather than being silently discarded
    other_execution = generator.gen_test_execution(
        test_execution.artefact_build, generator.gen_environment(name="other-env")
    )
    updated_result = {
        **minimum_result,
        "template_id": "corrected.template.id",
        "category": "corrected-category",
    }
    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{other_execution.id}/test-results",
            json=[updated_result],
        ),
        Permission.change_test,
    )
    assert response.status_code == 200
    _assert_results([updated_result], other_execution.test_results)

    # And the previously created test result now reflects the updated TestCase too
    assert test_execution.test_results[0].test_case.template_id == "corrected.template.id"
    assert test_execution.test_results[0].test_case.category == "corrected-category"


@pytest.mark.parametrize("field", ["name", "status"])
def test_required_fields(test_client: TestClient, test_execution: TestExecution, field: str):
    result = minimum_result.copy()
    result.pop(field)
    response = make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=[result]),
        Permission.change_test,
    )

    assert_fails_validation(response, field, "missing")


def test_batch_request(test_client: TestClient, test_execution: TestExecution):
    request = [
        {**maximum_result, "name": "test 1", "status": "PASSED"},
        {**maximum_result, "name": "test 2", "status": "FAILED"},
        {**maximum_result, "name": "test 3", "status": "SKIPPED"},
    ]

    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=request,
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    _assert_results(request, test_execution.test_results)


def test_multiple_batch_requests(test_client: TestClient, test_execution: TestExecution):
    request1 = [
        {**maximum_result, "name": "test 1", "status": "PASSED"},
        {**maximum_result, "name": "test 2", "status": "FAILED"},
        {**maximum_result, "name": "test 3", "status": "SKIPPED"},
    ]

    request2 = [
        {**maximum_result, "name": "test 4", "status": "PASSED"},
        {**maximum_result, "name": "test 5", "status": "FAILED"},
        {**maximum_result, "name": "test 6", "status": "SKIPPED"},
    ]

    make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=request1),
        Permission.change_test,
    )
    make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=request2),
        Permission.change_test,
    )

    _assert_results([*request1, *request2], test_execution.test_results)


def test_overwrites_result_if_matching_case_name(test_client: TestClient, test_execution: TestExecution):
    request1 = [{**minimum_result, "name": "same", "status": "FAILED"}]
    request2 = [{**minimum_result, "name": "same", "status": "PASSED"}]

    make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=request1),
        Permission.change_test,
    )
    make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=request2),
        Permission.change_test,
    )

    _assert_results(request2, test_execution.test_results)


def test_apply_test_result_attachment_rules(
    test_client: TestClient, test_execution: TestExecution, generator: DataGenerator
):
    issue = generator.gen_issue()

    attachment_rule_response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={
                "enabled": True,
                "families": [test_execution.artefact_build.artefact.family],
            },
        ),
        Permission.change_attachment_rule,
    )
    attachment_rule_id = attachment_rule_response.json()["id"]

    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[minimum_result],
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    assert test_execution.test_results[0].issue_attachments[0].issue_id == issue.id
    assert test_execution.test_results[0].issue_attachments[0].attachment_rule_id == attachment_rule_id


def _create_execution(generator: DataGenerator, family: str) -> TestExecution:
    artefact = generator.gen_artefact("beta", family=family, name=f"{family}-artefact")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment(name=f"{family}-environment")
    generator.gen_artefact_build_environment_review(artefact_build, environment)
    return generator.gen_test_execution(artefact_build, environment)


def test_same_case_name_in_different_families(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    name = "shared-test-case"
    submissions = [
        (
            _create_execution(generator, "snap"),
            {
                "name": name,
                "status": "PASSED",
                "template_id": "snap.template",
                "category": "snap-category",
            },
        ),
        (
            _create_execution(generator, "charm"),
            {
                "name": name,
                "status": "FAILED",
                "template_id": "charm.template",
                "category": "charm-category",
            },
        ),
    ]

    for execution, result in submissions:
        response = make_authenticated_request(
            partial(
                test_client.post,
                f"/v1/test-executions/{execution.id}/test-results",
                json=[result],
            ),
            Permission.change_test,
        )
        assert response.status_code == 200

    for execution, result in submissions:
        assert execution.test_results[0].test_case.template_id == result["template_id"]
        assert execution.test_results[0].test_case.category == result["category"]

    test_cases = db_session.query(TestCase).filter_by(name=name).order_by(TestCase.family).all()
    assert [(test_case.family, test_case.template_id, test_case.category) for test_case in test_cases] == [
        ("charm", "charm.template", "charm-category"),
        ("snap", "snap.template", "snap-category"),
    ]


def test_claims_legacy_test_case_without_family(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    name = "legacy-post-result-test-case"
    execution = _create_execution(generator, "snap")
    legacy = TestCase(
        name=name,
        family=None,
        category="legacy-category",
        template_id="legacy.template",
    )
    db_session.add(legacy)
    db_session.flush()
    legacy_id = legacy.id

    response = make_authenticated_request(
        partial(
            test_client.post,
            f"/v1/test-executions/{execution.id}/test-results",
            json=[
                {
                    "name": name,
                    "status": "PASSED",
                    "template_id": "snap.template",
                    "category": "snap-category",
                }
            ],
        ),
        Permission.change_test,
    )
    assert response.status_code == 200

    db_session.expire_all()
    test_cases = db_session.query(TestCase).filter_by(name=name).all()
    assert len(test_cases) == 1
    assert test_cases[0].id == legacy_id
    assert test_cases[0].family == "snap"
    assert test_cases[0].template_id == "snap.template"
    assert test_cases[0].category == "snap-category"

    # Once the legacy row is claimed, another family gets its own row.
    charm_execution = _create_execution(generator, "charm")
    response = make_authenticated_request(
        partial(
            test_client.post,
            f"/v1/test-executions/{charm_execution.id}/test-results",
            json=[
                {
                    "name": name,
                    "status": "PASSED",
                    "template_id": "charm.template",
                    "category": "charm-category",
                }
            ],
        ),
        Permission.change_test,
    )
    assert response.status_code == 200

    db_session.expire_all()
    test_cases = db_session.query(TestCase).filter_by(name=name).order_by(TestCase.family).all()
    assert [(test_case.family, test_case.template_id, test_case.category) for test_case in test_cases] == [
        ("charm", "charm.template", "charm-category"),
        ("snap", "snap.template", "snap-category"),
    ]
    by_family = {test_case.family: test_case for test_case in test_cases}
    assert by_family["snap"].id == legacy_id
    assert by_family["charm"].id != legacy_id
