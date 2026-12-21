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

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from test_observer.common import metric_collectors
from test_observer.common.config import METRICS_INIT_DAYS
from test_observer.common.enums import Permission
from test_observer.common.metric_collectors import _get_base_metric_labels
from test_observer.data_access.models import (
    Issue,
    IssueTestResultAttachment,
    TestExecution,
    TestResult,
)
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


def _post(test_client: TestClient, test_execution: TestExecution, name: str, status: str, **extra: str) -> None:
    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results", json=[{"name": name, "status": status, **extra}]
        ),
        Permission.change_test,
    )
    assert response.status_code == 200


def _gauge(metric: str, test_execution: TestExecution, name: str, status: str, **extra: str) -> float:
    labels = {**_get_base_metric_labels(test_execution), "test_name": name, "status": status, **extra}
    return REGISTRY.get_sample_value(metric, labels) or 0.0


def _attach_issue(db_session: Session, generator: DataGenerator, test_result: TestResult) -> Issue:
    issue = generator.gen_issue()
    db_session.add(IssueTestResultAttachment(issue_id=issue.id, test_result_id=test_result.id))
    db_session.commit()
    return issue


def test_duplicate_names_are_processed_once_using_the_last(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, generator: DataGenerator
):
    result_id, issue, gauges = _setup_triaged_result(
        test_client, test_execution, db_session, generator, "twice", "PASSED"
    )

    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[{"name": "twice", "status": "FAILED"}, {"name": "twice", "status": "PASSED"}],
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    db_session.expire_all()
    [result] = test_execution.test_results
    assert result.id == result_id
    assert [a.issue_id for a in result.issue_attachments] == [issue.id]
    assert gauges.delta() == (0, 0, 0, 0, 0, 0)


def _create_rule(test_client: TestClient, test_execution: TestExecution, issue: Issue, status: str) -> None:
    make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={
                "enabled": True,
                "families": [test_execution.artefact_build.artefact.family],
                "test_result_statuses": [status],
            },
        ),
        Permission.change_attachment_rule,
    )


class _Gauges:
    """Gauge deltas for one test case, since the shared registry keeps values across tests."""

    def __init__(self, test_execution: TestExecution, name: str, issue: Issue) -> None:
        self.test_execution = test_execution
        self.name = name
        self.metadata = {"metadata_category": "k", "metadata_value": "v"}
        self.triaged = {"issue_source": issue.source.value, "issue_project": issue.project, "issue_key": issue.key}
        self.start = self._read()

    def _read(self) -> tuple[float, ...]:
        gauges = []
        for metric, extra in (
            ("test_observer_test_results", {}),
            ("test_observer_test_results_metadata", self.metadata),
            ("test_observer_test_results_triaged", self.triaged),
        ):
            for status in ("PASSED", "FAILED"):
                gauges.append(_gauge(metric, self.test_execution, self.name, status, **extra))
        return tuple(gauges)

    def delta(self) -> tuple[float, ...]:
        return tuple(now - before for now, before in zip(self._read(), self.start, strict=True))


# Gauge order: results, metadata, triaged; each PASSED then FAILED
def _setup_triaged_result(
    test_client: TestClient,
    test_execution: TestExecution,
    db_session: Session,
    generator: DataGenerator,
    name: str,
    status: str,
    **extra: str,
) -> tuple[int, Issue, _Gauges]:
    make_authenticated_request(
        lambda: test_client.patch(
            f"/v1/test-executions/{test_execution.id}", json={"execution_metadata": {"k": ["v"]}}
        ),
        Permission.change_test,
    )
    _post(test_client, test_execution, name, status, **extra)
    [result] = test_execution.test_results
    issue = generator.gen_issue()
    db_session.add(IssueTestResultAttachment(issue_id=issue.id, test_result_id=result.id))
    db_session.commit()
    # The manual attachment is not counted by the gauges, so count it as a live attachment would be
    metric_collectors.update_triaged_results_metric(result, issue)
    return result.id, issue, _Gauges(test_execution, name, issue)


def test_reposting_an_identical_result_changes_nothing(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, generator: DataGenerator
):
    result_id, issue, gauges = _setup_triaged_result(
        test_client, test_execution, db_session, generator, "same", "PASSED", comment="c"
    )

    _post(test_client, test_execution, "same", "PASSED", comment="c")

    db_session.expire_all()
    [result] = test_execution.test_results
    assert result.id == result_id
    assert [a.issue_id for a in result.issue_attachments] == [issue.id]
    assert gauges.delta() == (0, 0, 0, 0, 0, 0)


def test_changing_the_status_clears_the_attachments_and_moves_the_gauges(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, generator: DataGenerator
):
    result_id, issue, gauges = _setup_triaged_result(
        test_client, test_execution, db_session, generator, "move", "PASSED"
    )
    rule_issue = generator.gen_issue(key="43")
    _create_rule(test_client, test_execution, rule_issue, "FAILED")
    rule_gauges = _Gauges(test_execution, "move", rule_issue)

    _post(test_client, test_execution, "move", "FAILED")

    db_session.expire_all()
    [result] = test_execution.test_results
    assert result.id == result_id
    # The manual attachment is gone and the matching rule attached its own issue
    assert [a.issue_id for a in result.issue_attachments] == [rule_issue.id]
    assert gauges.delta() == (-1, 1, -1, 1, -1, 0)
    # The rule-created attachment increments the triaged gauge for its status
    assert rule_gauges.delta() == (-1, 1, -1, 1, 0, 1)


def test_changing_a_failed_result_to_passed_clears_the_rule_attachment(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, generator: DataGenerator
):
    issue = generator.gen_issue()
    _create_rule(test_client, test_execution, issue, "FAILED")
    _post(test_client, test_execution, "ruled", "FAILED")
    assert [a.issue_id for a in test_execution.test_results[0].issue_attachments] == [issue.id]

    _post(test_client, test_execution, "ruled", "PASSED")

    db_session.expire_all()
    assert test_execution.test_results[0].issue_attachments == []


def test_changing_only_the_comment_clears_the_attachments_and_reapplies_rules(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, generator: DataGenerator
):
    result_id, issue, gauges = _setup_triaged_result(
        test_client, test_execution, db_session, generator, "text", "FAILED", comment="a"
    )
    rule_issue = generator.gen_issue(key="43")
    _create_rule(test_client, test_execution, rule_issue, "FAILED")
    rule_gauges = _Gauges(test_execution, "text", rule_issue)

    _post(test_client, test_execution, "text", "FAILED", comment="b")

    db_session.expire_all()
    [result] = test_execution.test_results
    assert result.id == result_id
    assert [a.issue_id for a in result.issue_attachments] == [rule_issue.id]
    # Only the triaged gauge of the cleared attachment moves
    assert gauges.delta() == (0, 0, 0, 0, 0, -1)
    # The rule-created attachment increments the triaged gauge for its status
    assert rule_gauges.delta() == (0, 0, 0, 0, 0, 1)


def test_reposting_updates_comment_and_io_log(test_client: TestClient, test_execution: TestExecution):
    _post(test_client, test_execution, "fields", "FAILED", comment="a", io_log="b")
    _post(test_client, test_execution, "fields", "FAILED", comment="c", io_log="d")

    [result] = test_execution.test_results
    assert (result.comment, result.io_log) == ("c", "d")


def test_duplicate_names_in_one_request_keep_the_last(
    test_client: TestClient, test_execution: TestExecution, generator: DataGenerator, db_session: Session
):
    issue = generator.gen_issue()
    make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={
                "enabled": True,
                "families": [test_execution.artefact_build.artefact.family],
                "test_result_statuses": ["FAILED"],
            },
        ),
        Permission.change_attachment_rule,
    )
    before = (
        _gauge("test_observer_test_results", test_execution, "dup", "FAILED"),
        _gauge("test_observer_test_results", test_execution, "dup", "PASSED"),
    )

    response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{test_execution.id}/test-results",
            json=[
                {"name": "dup", "status": "FAILED"},
                {"name": "other", "status": "PASSED"},
                {"name": "dup", "status": "PASSED", "comment": "last"},
            ],
        ),
        Permission.change_test,
    )

    assert response.status_code == 200
    db_session.expire_all()
    results = {result.test_case.name: result for result in test_execution.test_results}
    assert list(results) == ["dup", "other"]
    assert (results["dup"].status, results["dup"].comment) == ("PASSED", "last")
    # The discarded FAILED value must not trigger the rule or the metrics
    assert results["dup"].issue_attachments == []
    assert (
        _gauge("test_observer_test_results", test_execution, "dup", "FAILED"),
        _gauge("test_observer_test_results", test_execution, "dup", "PASSED"),
    ) == (
        before[0],
        before[1] + 1,
    )


def test_changing_the_status_applies_attachment_rules(
    test_client: TestClient, test_execution: TestExecution, generator: DataGenerator, db_session: Session
):
    issue = generator.gen_issue()
    make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={
                "enabled": True,
                "families": [test_execution.artefact_build.artefact.family],
                "test_result_statuses": ["FAILED"],
            },
        ),
        Permission.change_attachment_rule,
    )
    _post(test_client, test_execution, "rule", "PASSED")
    assert test_execution.test_results[0].issue_attachments == []

    _post(test_client, test_execution, "rule", "FAILED")

    db_session.expire_all()
    assert [a.issue_id for a in test_execution.test_results[0].issue_attachments] == [issue.id]


def test_changing_the_status_of_a_result_older_than_the_metrics_window_does_not_touch_gauges(
    test_client: TestClient, test_execution: TestExecution, db_session: Session
):
    _post(test_client, test_execution, "old", "PASSED")
    [result] = test_execution.test_results
    result.created_at = datetime.now() - timedelta(days=METRICS_INIT_DAYS + 1)
    db_session.commit()
    start = [_gauge("test_observer_test_results", test_execution, "old", s) for s in ("PASSED", "FAILED")]

    _post(test_client, test_execution, "old", "FAILED")

    # The initializer would not have counted the old result, so neither gauge moves
    assert [_gauge("test_observer_test_results", test_execution, "old", s) for s in ("PASSED", "FAILED")] == start


def test_changing_the_status_of_a_result_from_before_startup_with_metrics_init_disabled_does_not_touch_gauges(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(metric_collectors, "METRICS_INIT_ENABLED", False)
    _post(test_client, test_execution, "uninitialised", "PASSED")
    [result] = test_execution.test_results
    result.created_at = datetime.now() - timedelta(days=1)
    db_session.commit()
    start = [_gauge("test_observer_test_results", test_execution, "uninitialised", s) for s in ("PASSED", "FAILED")]

    _post(test_client, test_execution, "uninitialised", "FAILED")

    now = [_gauge("test_observer_test_results", test_execution, "uninitialised", s) for s in ("PASSED", "FAILED")]
    assert now == start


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
