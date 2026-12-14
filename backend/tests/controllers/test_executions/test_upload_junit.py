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

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from test_observer.common.config import METRICS_INIT_DAYS
from test_observer.common.enums import Permission
from test_observer.common.metric_collectors import _get_base_metric_labels
from test_observer.controllers.test_executions.junit import MAX_IO_LOG_CHARS
from test_observer.data_access.models import TestExecution
from test_observer.data_access.models_enums import TestResultStatus
from tests.conftest import make_authenticated_request
from tests.data_generator import DataGenerator

SAMPLES = Path(__file__).parent / "junit_samples"


def _post_junit(test_client: TestClient, execution_id: int, content: bytes) -> Response:
    return make_authenticated_request(
        lambda: test_client.post(
            f"/v1/test-executions/{execution_id}/junit",
            content=content,
            headers={"Content-Type": "application/xml"},
        ),
        Permission.change_test,
    )


def _metadata(test_execution: TestExecution, db_session: Session) -> dict[str, set[str]]:
    db_session.refresh(test_execution)
    result: dict[str, set[str]] = {}
    for row in test_execution.execution_metadata:
        result.setdefault(row.category, set()).add(row.value)
    return result


def test_missing_test_execution(test_client: TestClient):
    response = _post_junit(test_client, 1, b"<testsuite/>")

    assert response.status_code == 404


@pytest.mark.parametrize("sample", ["pytest_xunit1.xml", "pytest_xunit2.xml", "bare_testsuite.xml"])
def test_pytest_output(test_client: TestClient, test_execution: TestExecution, db_session: Session, sample: str):
    response = _post_junit(test_client, test_execution.id, (SAMPLES / sample).read_bytes())

    assert response.status_code == 200
    assert response.json() == {
        "test_results": 6,
        "passed": 2,
        "failed": 2,
        "skipped": 2,
        "execution_metadata_categories": 3,
        "execution_metadata_values": 4,
        "truncated": 0,
        "warnings": [],
    }
    results = {r.test_case.name: r for r in test_execution.test_results}
    assert len(results) == 6
    failed = results["test_fail"]
    assert failed.status == "FAILED"
    assert failed.test_case.category == "pytest"
    assert failed.test_case.template_id == "samples.test_sample.TestDb"
    assert failed.comment == "AssertionError: one is not two\nassert 1 == 2"
    assert "about to fail" in failed.io_log
    assert _metadata(test_execution, db_session) == {
        "charm_qa:charm": {"postgresql-k8s"},
        "charm_qa:warning": {'slow, "quoted" & <odd>', "second warning"},
        "charm_qa:juju": {'["3.6.1"]'},
    }


def test_zero_test_cases_record_only_metadata(
    test_client: TestClient, test_execution: TestExecution, db_session: Session
):
    response = _post_junit(test_client, test_execution.id, (SAMPLES / "planning.xml").read_bytes())

    assert response.status_code == 200
    assert response.json()["test_results"] == 0
    assert test_execution.test_results == []
    assert _metadata(test_execution, db_session) == {
        "charm_qa:planning:failure:reason": {"no candidate bundle"},
        "charm_qa:charm": {"postgresql-k8s"},
    }


def test_uploads_merge_per_test_case(test_client: TestClient, test_execution: TestExecution, db_session: Session):
    first = b"""<testsuite name="s"><properties><property name="k" value="a"/></properties>
        <testcase name="t1" classname="c"><failure message="boom"/></testcase>
        <testcase name="t2"/></testsuite>"""
    second = b"""<testsuite name="s"><properties><property name="k" value="b"/></properties>
        <testcase name="t1" classname="c"/><testcase name="t3"><skipped message="why"/></testcase></testsuite>"""

    assert _post_junit(test_client, test_execution.id, first).status_code == 200
    assert _post_junit(test_client, test_execution.id, second).status_code == 200

    statuses = {r.test_case.name: (r.status, r.comment) for r in test_execution.test_results}
    assert statuses == {"t1": ("PASSED", ""), "t2": ("PASSED", ""), "t3": ("SKIPPED", "why")}
    assert _metadata(test_execution, db_session) == {"k": {"a", "b"}}


def test_results_from_other_endpoints_are_kept(test_client: TestClient, test_execution: TestExecution):
    other = [{"name": "from-results-endpoint", "status": "FAILED"}]
    make_authenticated_request(
        lambda: test_client.post(f"/v1/test-executions/{test_execution.id}/test-results", json=other),
        Permission.change_test,
    )

    response = _post_junit(test_client, test_execution.id, b'<testsuite><testcase name="t"/></testsuite>')

    assert response.status_code == 200
    assert {r.test_case.name for r in test_execution.test_results} == {"from-results-endpoint", "t"}


def test_other_executions_are_untouched(
    test_client: TestClient, test_execution: TestExecution, generator: DataGenerator, db_session: Session
):
    other = generator.gen_test_execution(test_execution.artefact_build, generator.gen_environment(name="other"))

    _post_junit(test_client, test_execution.id, b'<testsuite><testcase name="t"/></testsuite>')

    db_session.refresh(other)
    assert other.test_results == []


def test_oversized_io_log_is_truncated(test_client: TestClient, test_execution: TestExecution):
    log = "x" * (MAX_IO_LOG_CHARS + 7)
    content = f'<testsuite><testcase name="t"><system-out>{log}</system-out></testcase></testsuite>'.encode()

    response = _post_junit(test_client, test_execution.id, content)

    assert response.status_code == 200
    assert response.json()["truncated"] == 1
    assert "Truncated io_log" in response.json()["warnings"][0]
    [result] = test_execution.test_results
    assert result.io_log == "[truncated 7 characters]\n" + "x" * MAX_IO_LOG_CHARS


def test_duplicate_test_cases_are_counted_once(test_client: TestClient, test_execution: TestExecution):
    content = b'<testsuite><testcase name="t"/><testcase name="t"><failure/></testcase></testsuite>'

    response = _post_junit(test_client, test_execution.id, content)

    assert response.status_code == 200
    assert (response.json()["test_results"], response.json()["passed"], response.json()["failed"]) == (1, 0, 1)
    assert [r.status for r in test_execution.test_results] == [TestResultStatus.FAILED]


def test_attachment_rules_match_metadata_from_the_same_upload(
    test_client: TestClient, test_execution: TestExecution, generator: DataGenerator
):
    issue = generator.gen_issue()
    rule_response = make_authenticated_request(
        lambda: test_client.post(
            f"/v1/issues/{issue.id}/attachment-rules",
            json={"enabled": True, "execution_metadata": {"k": ["v"]}},
        ),
        Permission.change_attachment_rule,
    )
    content = b'<testsuite><properties><property name="k" value="v"/></properties><testcase name="t"/></testsuite>'

    assert _post_junit(test_client, test_execution.id, content).status_code == 200

    [result] = test_execution.test_results
    assert [a.attachment_rule_id for a in result.issue_attachments] == [rule_response.json()["id"]]


def test_reuploading_keeps_result_metric_correct(test_client: TestClient, test_execution: TestExecution):
    labels = {**_get_base_metric_labels(test_execution), "test_name": "reupload"}

    def metric(status: str) -> float:
        return REGISTRY.get_sample_value("test_observer_test_results", {**labels, "status": status}) or 0.0

    # The registry is shared across tests, so compare against the starting values
    start_passed, start_failed = metric("PASSED"), metric("FAILED")

    for content, passed, failed in [
        (b'<testsuite><testcase name="reupload"/></testsuite>', 1, 0),
        (b'<testsuite><testcase name="reupload"/></testsuite>', 1, 0),
        (b'<testsuite><testcase name="reupload"><failure/></testcase></testsuite>', 0, 1),
    ]:
        assert _post_junit(test_client, test_execution.id, content).status_code == 200
        assert (metric("PASSED") - start_passed, metric("FAILED") - start_failed) == (passed, failed)


def test_reuploading_updates_results_in_place(test_client: TestClient, test_execution: TestExecution):
    assert (
        _post_junit(test_client, test_execution.id, b'<testsuite><testcase name="same"/></testsuite>').status_code
        == 200
    )
    [result] = test_execution.test_results
    result_id = result.id

    failing = b'<testsuite><testcase name="same"><failure/></testcase></testsuite>'
    assert _post_junit(test_client, test_execution.id, failing).status_code == 200

    [result] = test_execution.test_results
    assert (result.id, result.status) == (result_id, "FAILED")


def test_replacing_a_result_older_than_the_metrics_window_does_not_decrement(
    test_client: TestClient, test_execution: TestExecution, db_session: Session
):
    labels = {**_get_base_metric_labels(test_execution), "test_name": "old"}

    def metric(status: str) -> float:
        return REGISTRY.get_sample_value("test_observer_test_results", {**labels, "status": status}) or 0.0

    assert (
        _post_junit(test_client, test_execution.id, b'<testsuite><testcase name="old"/></testsuite>').status_code == 200
    )
    start_passed = metric("PASSED")
    [result] = test_execution.test_results
    result.created_at = datetime.now() - timedelta(days=METRICS_INIT_DAYS + 1)
    db_session.commit()

    content = b'<testsuite><testcase name="old"><failure/></testcase></testsuite>'
    assert _post_junit(test_client, test_execution.id, content).status_code == 200

    # The initializer would not have counted the old result, so it must not go negative
    assert metric("PASSED") == start_passed


def test_reuploading_keeps_metadata_metric_correct(test_client: TestClient, test_execution: TestExecution):
    labels = {**_get_base_metric_labels(test_execution), "test_name": "meta", "metadata_category": "k"}

    def metric(status: str) -> float:
        value = REGISTRY.get_sample_value(
            "test_observer_test_results_metadata", {**labels, "status": status, "metadata_value": "v"}
        )
        return value or 0.0

    start_passed, start_failed = metric("PASSED"), metric("FAILED")
    xml = (
        '<testsuite><properties><property name="k" value="v"/></properties>'
        '<testcase name="meta">{}</testcase></testsuite>'
    )

    for body, passed, failed in [(xml.format(""), 1, 0), (xml.format(""), 1, 0), (xml.format("<failure/>"), 0, 1)]:
        assert _post_junit(test_client, test_execution.id, body.encode()).status_code == 200
        assert (metric("PASSED") - start_passed, metric("FAILED") - start_failed) == (passed, failed)


@pytest.mark.parametrize("content", [b"", b"not xml", b"<html/>", b'<!DOCTYPE d [<!ENTITY e "x">]><testsuite/>'])
def test_invalid_xml_is_rejected_without_changes(
    test_client: TestClient, test_execution: TestExecution, db_session: Session, content: bytes
):
    response = _post_junit(test_client, test_execution.id, content)

    assert response.status_code == 422
    assert test_execution.test_results == []
    assert _metadata(test_execution, db_session) == {}


def test_oversized_upload_is_rejected(
    test_client: TestClient, test_execution: TestExecution, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("test_observer.controllers.test_executions.upload_junit.MAX_JUNIT_BYTES", 10)

    response = _post_junit(test_client, test_execution.id, b"<testsuite/>")

    assert response.status_code == 413
