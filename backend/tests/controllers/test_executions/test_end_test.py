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

from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from test_observer.common.config import METRICS_INIT_DAYS
from test_observer.common.enums import Permission
from test_observer.common.metric_collectors import _get_base_metric_labels
from test_observer.data_access.models import Issue, IssueTestResultAttachment, TestExecution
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


def test_end_test_keeps_the_last_of_repeated_test_names(test_client: TestClient, generator: DataGenerator):
    artefact_build = generator.gen_artefact_build(generator.gen_artefact("beta"))
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(artefact_build, environment, ci_link="http://localhost")
    generator.gen_artefact_build_environment_review(artefact_build, environment)

    def result(name: str, status: str, comment: str) -> dict[str, str]:
        return {"name": name, "status": status, "category": "cat", "comment": comment, "io_log": ""}

    response = make_authenticated_request(
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "c3_link": "",
                "test_results": [
                    result("repeated", "fail", "first"),
                    result("single", "pass", ""),
                    result("repeated", "pass", "last"),
                ],
                "relevant_links": [],
            },
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    stored = {r.test_case.name: r for r in test_execution.test_results}
    assert list(stored) == ["repeated", "single"]
    assert (stored["repeated"].status, stored["repeated"].comment) == ("PASSED", "last")
    assert test_execution.status == "PASSED"


def _end_test(test_client: TestClient, test_execution: TestExecution, status: str) -> None:
    response = make_authenticated_request(
        lambda: test_client.put(
            "/v1/test-executions/end-test",
            json={
                "ci_link": test_execution.ci_link,
                "test_results": [
                    {"name": "resent", "status": status, "category": "", "comment": "", "io_log": ""},
                ],
            },
        ),
        Permission.change_test,
    )
    assert response.status_code == 200


def _triaged(test_execution: TestExecution, issue: Issue, status: str) -> float:
    labels = {
        **_get_base_metric_labels(test_execution),
        "test_name": "resent",
        "status": status,
        "issue_source": issue.source.value,
        "issue_project": issue.project,
        "issue_key": issue.key,
    }
    return REGISTRY.get_sample_value("test_observer_test_results_triaged", labels) or 0


def _create_rule(test_client: TestClient, test_execution: TestExecution, issue: Issue) -> None:
    make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={"enabled": True, "families": [test_execution.artefact_build.artefact.family]},
        ),
        Permission.change_attachment_rule,
    ).raise_for_status()


def test_resending_end_test_counts_the_rule_attachment_once(test_client: TestClient, generator: DataGenerator):
    artefact_build = generator.gen_artefact_build(generator.gen_artefact("beta"))
    test_execution = generator.gen_test_execution(
        artefact_build, generator.gen_environment(), ci_link="http://localhost"
    )
    issue = generator.gen_issue()
    _create_rule(test_client, test_execution, issue)
    passed = _triaged(test_execution, issue, "PASSED")
    failed = _triaged(test_execution, issue, "FAILED")

    _end_test(test_client, test_execution, "pass")
    _end_test(test_client, test_execution, "pass")

    assert _triaged(test_execution, issue, "PASSED") == passed + 1

    # A different status moves the attachment to the new status
    _end_test(test_client, test_execution, "fail")

    assert _triaged(test_execution, issue, "PASSED") == passed
    assert _triaged(test_execution, issue, "FAILED") == failed + 1


def test_resending_end_test_uncounts_a_manual_attachment(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    artefact_build = generator.gen_artefact_build(generator.gen_artefact("beta"))
    test_execution = generator.gen_test_execution(
        artefact_build, generator.gen_environment(), ci_link="http://localhost"
    )
    issue = generator.gen_issue()
    _end_test(test_client, test_execution, "pass")
    before = _triaged(test_execution, issue, "PASSED")
    make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attach", json={"test_results": [test_execution.test_results[0].id]}
        ),
        Permission.change_issue_attachment,
    ).raise_for_status()
    assert _triaged(test_execution, issue, "PASSED") == before + 1

    _end_test(test_client, test_execution, "pass")

    db_session.expire_all()
    assert test_execution.test_results[0].issue_attachments == []
    assert _triaged(test_execution, issue, "PASSED") == before


def test_resending_end_test_ignores_attachments_the_gauge_never_counted(
    test_client: TestClient, generator: DataGenerator, db_session: Session
):
    artefact_build = generator.gen_artefact_build(generator.gen_artefact("beta"))
    test_execution = generator.gen_test_execution(
        artefact_build, generator.gen_environment(), ci_link="http://localhost"
    )
    issue = generator.gen_issue()
    _end_test(test_client, test_execution, "pass")
    # The initializer skips results older than the metrics window
    [result] = test_execution.test_results
    result.created_at = datetime.now() - timedelta(days=METRICS_INIT_DAYS + 1)
    db_session.add(IssueTestResultAttachment(issue_id=issue.id, test_result_id=result.id))
    db_session.commit()
    before = _triaged(test_execution, issue, "PASSED")

    _end_test(test_client, test_execution, "pass")

    assert _triaged(test_execution, issue, "PASSED") == before
