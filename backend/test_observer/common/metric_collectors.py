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

from datetime import datetime
from typing import TYPE_CHECKING

from prometheus_client import Gauge

from test_observer.common.metrics import (
    test_results,
    test_results_metadata,
    test_results_triaged,
)

if TYPE_CHECKING:
    from test_observer.controllers.execution_metadata.models import ExecutionMetadata
    from test_observer.controllers.test_executions.models import TestResultRequest
    from test_observer.data_access.models import (
        Issue,
        TestCase,
        TestExecution,
        TestResult,
    )
    from test_observer.data_access.models_enums import TestResultStatus

from test_observer.common.config import METRICS_INIT_ENABLED
from test_observer.common.metrics_initializer import _get_cutoff_date
from test_observer.data_access.models import TestExecution


def _get_base_metric_labels(test_execution: TestExecution) -> dict[str, str]:
    """
    Extract base metric labels from a test execution.

    Works for all families. Family-specific fields are set to empty
    string when not applicable.
    """
    artefact = test_execution.artefact_build.artefact

    return {
        "family": artefact.family,
        "artefact_name": artefact.name,
        "artefact_stage": artefact.stage,
        "track": artefact.track or "",
        "series": artefact.series or "",
        "os": artefact.os or "",
        "environment_name": test_execution.environment.name,
        "test_plan": test_execution.test_plan.name,
    }


def update_test_results_metric(
    test_execution: "TestExecution",
    test_case: "TestCase",
    result: "TestResultRequest",
) -> None:
    """Update basic test results metric for ALL families."""
    base_labels = _get_base_metric_labels(test_execution)

    test_results.labels(
        **base_labels,
        test_name=test_case.name,
        status=result.status.value,
    ).inc()
    _adjust_metadata_metric(test_execution, test_case.name, result.status.value, 1)


_PROCESS_STARTED_AT = datetime.utcnow()


def _is_counted_in_metrics(test_result: "TestResult") -> bool:
    """
    Whether the gauges include the result.

    This is an approximation of what this process has counted: the initializer
    skips results older than METRICS_INIT_DAYS (or all pre-existing results when
    disabled), while live increments are never aged out of a long-running process.
    Status changes of results outside the window are therefore not reflected.
    """
    if not METRICS_INIT_ENABLED and test_result.created_at <= _PROCESS_STARTED_AT:
        return False
    cutoff = _get_cutoff_date()
    return cutoff is None or test_result.created_at > cutoff


def _adjust_metadata_metric(test_execution: "TestExecution", test_name: str, status: str, delta: int) -> None:
    """Move the metadata metric for one result by the execution's attached metadata."""
    base_labels = _get_base_metric_labels(test_execution)
    for row in test_execution.execution_metadata:
        test_results_metadata.labels(
            **base_labels,
            test_name=test_name,
            status=status,
            metadata_category=row.category,
            metadata_value=row.value,
        ).inc(delta)


def update_test_result_status_metric(
    test_execution: "TestExecution",
    test_result: "TestResult",
    old_status: "TestResultStatus",
    cleared_issues: "list[Issue]",
) -> None:
    """Update gauges after a result changed and its issue attachments were cleared.

    The triaged gauges lose the cleared attachments under old_status, even if the status is unchanged.
    The result and metadata gauges move from old_status to the current status.
    """
    if not _is_counted_in_metrics(test_result):
        return

    base_labels = _get_base_metric_labels(test_execution)
    test_name = test_result.test_case.name
    for issue in cleared_issues:
        _triaged_metric(base_labels, test_name, old_status, issue).dec()

    if old_status == test_result.status:
        return
    for status, delta in ((old_status, -1), (test_result.status, 1)):
        test_results.labels(**base_labels, test_name=test_name, status=status.value).inc(delta)
        _adjust_metadata_metric(test_execution, test_name, status.value, delta)


def _triaged_metric(base_labels: dict[str, str], test_name: str, status: "TestResultStatus", issue: "Issue") -> Gauge:
    return test_results_triaged.labels(
        **base_labels,
        test_name=test_name,
        status=status.value,
        issue_source=issue.source.value,
        issue_project=issue.project,
        issue_key=issue.key,
    )


def update_triaged_results_metric(
    test_result: "TestResult",
    issue: "Issue",
    increment: bool = True,
) -> None:
    """Update triaged results metric for ALL families.

    Args:
        test_result: The test result to update metrics for
        issue: The issue to update metrics for
        increment: Whether to increment (True) or decrement (False) the metric
    """
    test_execution = test_result.test_execution
    base_labels = _get_base_metric_labels(test_execution)

    metric = _triaged_metric(base_labels, test_result.test_case.name, test_result.status, issue)
    if increment:
        metric.inc()
    else:
        metric.dec()


def update_execution_metadata_metric(
    test_execution: "TestExecution",
    execution_metadata: "ExecutionMetadata",
) -> None:
    """Update execution metadata metric for ALL families."""
    base_labels = _get_base_metric_labels(test_execution)
    execution_metadata_rows = execution_metadata.to_rows()

    for test_result in test_execution.test_results:
        if not _is_counted_in_metrics(test_result):
            continue
        for metadata_row in execution_metadata_rows:
            test_results_metadata.labels(
                **base_labels,
                test_name=test_result.test_case.name,
                status=test_result.status.value,
                metadata_category=metadata_row.category,
                metadata_value=metadata_row.value,
            ).inc()
