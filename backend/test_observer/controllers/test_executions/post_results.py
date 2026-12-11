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

from fastapi import Depends, HTTPException, Security
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from test_observer.common.enums import Permission
from test_observer.common.metric_collectors import (
    update_test_result_status_metric,
    update_test_results_metric,
)
from test_observer.common.permissions import permission_checker
from test_observer.controllers.issues.attachment_rules_logic import (
    apply_test_result_attachment_rules,
)
from test_observer.controllers.test_executions.models import TestResultRequest
from test_observer.data_access.models import (
    ArtefactBuild,
    IssueTestResultAttachment,
    TestCase,
    TestExecution,
    TestResult,
)
from test_observer.data_access.repository import get_or_create
from test_observer.data_access.setup import get_db

from .logic import collapse_repeated_test_names
from .router import router


@router.post(
    "/{id}/test-results",
    dependencies=[Security(permission_checker, scopes=[Permission.change_test])],
)
def post_results(
    id: int,
    request: list[TestResultRequest],
    db: Session = Depends(get_db),
):
    test_execution = lock_test_execution(db, id)
    upsert_test_results(db, test_execution, request)
    db.commit()


def lock_test_execution(db: Session, id: int) -> TestExecution:
    # Serialise concurrent requests for the same execution. Without this lock,
    # a retry can miss uncommitted inserts from the first request (READ COMMITTED)
    # and produce duplicate rows.
    test_execution = db.get(
        TestExecution,
        id,
        options=[
            selectinload(TestExecution.artefact_build).selectinload(ArtefactBuild.artefact),
            selectinload(TestExecution.environment),
            selectinload(TestExecution.execution_metadata),
        ],
        with_for_update=True,
    )

    if test_execution is None:
        raise HTTPException(status_code=404, detail="TestExecution not found")

    return test_execution


def upsert_test_results(db: Session, test_execution: TestExecution, results: list[TestResultRequest]) -> None:
    """Create or update the execution's result for each given test case, leaving its other results alone."""
    results = collapse_repeated_test_names(test_execution.id, results)

    existing_results: dict[int, TestResult] = {}
    for existing in db.scalars(
        select(TestResult)
        .join(TestCase)
        .where(
            TestResult.test_execution_id == test_execution.id,
            TestCase.name.in_({result.name for result in results}),
        )
        .options(
            selectinload(TestResult.test_case),
            selectinload(TestResult.issue_attachments).selectinload(IssueTestResultAttachment.issue),
        )
    ):
        existing_results[existing.test_case_id] = existing

    for result in results:
        test_case = get_or_create(
            db,
            TestCase,
            filter_kwargs={"name": result.name},
            creation_kwargs={
                "category": result.category,
                "template_id": result.template_id,
            },
        )

        # get_or_create doesn't update fields on an already existing row,
        # so keep category/template_id in sync with the latest submission
        # (e.g. after an upstream naming fix or file move).
        if result.category and test_case.category != result.category:
            test_case.category = result.category
        if result.template_id and test_case.template_id != result.template_id:
            test_case.template_id = result.template_id

        test_result = existing_results.get(test_case.id)
        if test_result is None:
            test_result = TestResult(
                test_execution=test_execution,
                test_case=test_case,
                status=result.status,
                comment=result.comment,
                io_log=result.io_log,
            )
            db.add(test_result)
            db.flush()
            existing_results[test_case.id] = test_result
            apply_test_result_attachment_rules(db, test_result)
            update_test_results_metric(test_execution, test_case, result)
            continue

        # Update in place so the result keeps its id; an identical re-post changes nothing
        if (test_result.status, test_result.comment, test_result.io_log) == (
            result.status,
            result.comment,
            result.io_log,
        ):
            continue

        # The new result may not be what was triaged, so start untriaged and let the rules decide
        old_status = test_result.status
        cleared_issues = [attachment.issue for attachment in test_result.issue_attachments]
        db.execute(delete(IssueTestResultAttachment).where(IssueTestResultAttachment.test_result_id == test_result.id))
        db.expire(test_result, ["issue_attachments"])
        test_result.status = result.status
        test_result.comment = result.comment
        test_result.io_log = result.io_log
        db.flush()
        update_test_result_status_metric(test_execution, test_result, old_status, cleared_issues)
        apply_test_result_attachment_rules(db, test_result)
