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

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from test_observer.common.enums import Permission
from test_observer.data_access.models import TestCase
from test_observer.data_access.models_enums import (
    TestExecutionStatus,
    TestResultStatus,
)
from tests.conftest import make_authenticated_request
from tests.data_generator import DataGenerator


def test_report_test_execution_data(test_client: TestClient, generator: DataGenerator):
    c3_link = "http://c3.localhost"
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment()
    initial_relevant_links_for_gen = [
        {"label": "Build Log", "url": "http://example.com/build-log"},
        {"label": "Wiki", "url": "http://example.com/wiki"},
    ]
    test_execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://localhost",
        relevant_links=initial_relevant_links_for_gen,
    )
    generator.gen_artefact_build_environment_review(artefact_build, environment)
    test_case = generator.gen_test_case()

    response = make_authenticated_request(
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "c3_link": c3_link,
                "checkbox_version": "3.3.0",
                "test_results": [
                    {
                        "name": test_case.name,
                        "status": "pass",
                        "category": test_case.category,
                        "comment": "",
                        "io_log": "",
                    },
                    {
                        "name": "disk/stats_nvme0n1",
                        "template_id": "disk/stats_name",
                        "status": "skip",
                        "category": "",
                        "comment": "",
                        "io_log": "",
                    },
                ],
                "relevant_links": [{"label": link.label, "url": link.url} for link in test_execution.relevant_links],
            },
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    assert test_execution.status == TestExecutionStatus.PASSED
    assert test_execution.c3_link == c3_link
    assert test_execution.checkbox_version == "3.3.0"
    assert test_execution.test_results[0].test_case.name == test_case.name
    assert test_execution.test_results[0].status == TestResultStatus.PASSED
    assert test_execution.test_results[0].test_case.template_id == test_case.template_id
    assert test_execution.test_results[1].test_case.name == "disk/stats_nvme0n1"
    assert test_execution.test_results[1].status == TestResultStatus.SKIPPED
    assert test_execution.test_results[1].test_case.template_id == "disk/stats_name"
    assert len(test_execution.relevant_links) == 2
    assert test_execution.relevant_links[0].label == "Build Log"
    assert test_execution.relevant_links[0].url == "http://example.com/build-log"
    assert test_execution.relevant_links[1].label == "Wiki"
    assert test_execution.relevant_links[1].url == "http://example.com/wiki"


def test_end_test_is_idempotent(test_client: TestClient, generator: DataGenerator, db_session: Session):
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://localhost",
        relevant_links=[{"label": "Docs", "url": "http://docs.example.com"}],
    )
    generator.gen_artefact_build_environment_review(artefact_build, environment)

    for _ in range(2):
        make_authenticated_request(
            lambda: test_client.put(
                "/v1/test-executions/end-test",
                json={
                    "ci_link": test_execution.ci_link,
                    "test_results": [
                        {
                            "name": "test name",
                            "status": "pass",
                            "category": "test category",
                            "comment": "",
                            "io_log": "",
                        }
                    ],
                    "relevant_links": [
                        {"label": link.label, "url": link.url} for link in test_execution.relevant_links
                    ],
                },
            ),
            Permission.change_test,
        )

    db_session.refresh(test_execution)
    assert len(test_execution.test_results) == 1
    assert len(test_execution.relevant_links) == 1
    assert test_execution.relevant_links[0].label == "Docs"
    assert test_execution.relevant_links[0].url == "http://docs.example.com"


def test_end_test_updates_template_id(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://localhost",
        relevant_links=[{"label": "Report", "url": "http://report.example.com"}],
    )
    generator.gen_artefact_build_environment_review(artefact_build, environment)
    test_case = generator.gen_test_case(template_id="")

    response = make_authenticated_request(
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "c3_link": "",
                "test_results": [
                    {
                        "name": test_case.name,
                        "status": "pass",
                        "category": test_case.category,
                        "template_id": "some template id",
                        "comment": "",
                        "io_log": "",
                    }
                ],
                "relevant_links": [{"label": link.label, "url": link.url} for link in test_execution.relevant_links],
            },
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    assert test_execution.test_results[0].test_case.template_id == "some template id"
    assert len(test_execution.relevant_links) == 1
    assert test_execution.relevant_links[0].label == "Report"
    assert test_execution.relevant_links[0].url == "http://report.example.com"


def test_end_test_updates_category(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://localhost",
        relevant_links=[{"label": "Report", "url": "http://report.example.com"}],
    )
    generator.gen_artefact_build_environment_review(artefact_build, environment)
    test_case = generator.gen_test_case(category="stale-category")

    response = make_authenticated_request(
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "c3_link": "",
                "test_results": [
                    {
                        "name": test_case.name,
                        "status": "pass",
                        "category": "updated-category",
                        "comment": "",
                        "io_log": "",
                    }
                ],
                "relevant_links": [{"label": link.label, "url": link.url} for link in test_execution.relevant_links],
            },
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    assert test_case.category == "updated-category"
    assert test_execution.test_results[0].test_case.category == "updated-category"
    assert len(test_execution.relevant_links) == 1
    assert test_execution.relevant_links[0].label == "Report"
    assert test_execution.relevant_links[0].url == "http://report.example.com"


def test_apply_test_result_attachment_rules(test_client: TestClient, generator: DataGenerator):
    artefact = generator.gen_artefact("beta")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://localhost",
    )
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
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "test_results": [
                    {
                        "name": "some-name",
                        "status": "pass",
                        "category": "",
                        "template_id": "",
                        "comment": "",
                        "io_log": "",
                    }
                ],
            },
        ),
        Permission.change_test,
    )
    response.raise_for_status()

    assert response.status_code == 200
    assert test_execution.test_results[0].issue_attachments[0].issue_id == issue.id
    assert test_execution.test_results[0].issue_attachments[0].attachment_rule_id == attachment_rule_id


def test_end_test_same_case_name_in_different_families(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    name = "shared-end-test-case"
    submissions = []
    for family in ("snap", "charm"):
        artefact = generator.gen_artefact("beta", family=family, name=f"{family}-artefact")
        artefact_build = generator.gen_artefact_build(artefact)
        environment = generator.gen_environment(name=f"{family}-environment")
        generator.gen_artefact_build_environment_review(artefact_build, environment)
        test_execution = generator.gen_test_execution(
            artefact_build,
            environment,
            ci_link=f"http://{family}.localhost",
        )
        submissions.append(
            (
                test_execution,
                {
                    "name": name,
                    "status": "pass",
                    "template_id": f"{family}.template",
                    "category": f"{family}-category",
                    "comment": "",
                    "io_log": "",
                },
            )
        )

    for test_execution, result in submissions:
        response = make_authenticated_request(
            partial(
                test_client.put,
                "/v1/test-executions/end-test",
                json={"ci_link": test_execution.ci_link, "test_results": [result]},
            ),
            Permission.change_test,
        )
        assert response.status_code == 200

    for test_execution, result in submissions:
        assert test_execution.test_results[0].test_case.template_id == result["template_id"]
        assert test_execution.test_results[0].test_case.category == result["category"]

    test_cases = db_session.query(TestCase).filter_by(name=name).order_by(TestCase.family).all()
    assert [(test_case.family, test_case.template_id, test_case.category) for test_case in test_cases] == [
        ("charm", "charm.template", "charm-category"),
        ("snap", "snap.template", "snap-category"),
    ]


def test_end_test_claims_legacy_test_case_without_family(
    test_client: TestClient,
    generator: DataGenerator,
    db_session: Session,
):
    name = "legacy-end-test-test-case"
    artefact = generator.gen_artefact("beta", family="snap", name="snap-legacy-artefact")
    artefact_build = generator.gen_artefact_build(artefact)
    environment = generator.gen_environment(name="snap-legacy-environment")
    generator.gen_artefact_build_environment_review(artefact_build, environment)
    execution = generator.gen_test_execution(
        artefact_build,
        environment,
        ci_link="http://snap-legacy.localhost",
    )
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
            test_client.put,
            "/v1/test-executions/end-test",
            json={
                "ci_link": execution.ci_link,
                "test_results": [
                    {
                        "name": name,
                        "status": "pass",
                        "template_id": "snap.template",
                        "category": "snap-category",
                        "comment": "",
                        "io_log": "",
                    }
                ],
            },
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
