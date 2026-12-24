# Copyright 2025 Canonical Ltd.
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
# SPDX-FileCopyrightText: Copyright 2025 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    exists,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import InstrumentedAttribute

from test_observer.common.metric_collectors import update_triaged_results_metric
from test_observer.data_access.models import (
    Issue,
    IssueTestResultAttachment,
    IssueTestResultAttachmentRule,
    IssueTestResultAttachmentRuleExecutionMetadata,
    TestExecution,
    TestExecutionMetadata,
    TestExecutionRerunRequest,
    TestResult,
)


def _array_empty_or_contains(array: InstrumentedAttribute, value: ColumnElement) -> ColumnElement[bool]:
    return or_(
        func.cardinality(array) == 0,
        array.any(value),
    )


def _filter_by_execution_metadata(
    stmt: Select[tuple[IssueTestResultAttachmentRule]],
    test_result: TestResult,
) -> Select[tuple[IssueTestResultAttachmentRule]]:
    # Step 1: Build join condition for TestExecutionMetadata
    # We want to match each attachment rule's metadata requirements to the actual
    # metadata present in the test execution.
    # This join condition ensures that only metadata for the current test execution,
    # with matching category and value, is considered.
    join_condition = and_(
        TestExecutionMetadata.test_executions.any(TestExecution.id == test_result.test_execution_id),
        TestExecutionMetadata.category == IssueTestResultAttachmentRuleExecutionMetadata.category,
        TestExecutionMetadata.value == IssueTestResultAttachmentRuleExecutionMetadata.value,
    )

    # Step 2: Build the unmatched_categories subquery
    # For each attachment rule, we need to identify categories that are required by
    # the rule but do not exist (or do not have a matching value) in the
    # test execution's metadata.
    # This subquery finds (rule_id, category) pairs for unfulfilled metadata.
    unmatched_categories_query = select(
        IssueTestResultAttachmentRuleExecutionMetadata.attachment_rule_id,
        IssueTestResultAttachmentRuleExecutionMetadata.category,
    )
    unmatched_categories_query = unmatched_categories_query.outerjoin(
        TestExecutionMetadata,
        join_condition,
    )
    unmatched_categories_query = unmatched_categories_query.group_by(
        IssueTestResultAttachmentRuleExecutionMetadata.attachment_rule_id,
        IssueTestResultAttachmentRuleExecutionMetadata.category,
    )
    unmatched_categories_query = unmatched_categories_query.having(func.count(TestExecutionMetadata.value) == 0)
    unmatched_categories = unmatched_categories_query.subquery()

    # Step 3: Exclude rules with unmatched categories
    # If any required category for a rule is not matched by the test execution's
    # metadata, that rule should not apply.
    # This exclusion ensures that only rules for which all required categories are
    # satisfied are kept.
    exclusion_condition = ~exists(
        select(1)
        .select_from(unmatched_categories)
        .where(unmatched_categories.c.attachment_rule_id == IssueTestResultAttachmentRule.id)
    )
    stmt = stmt.where(exclusion_condition)

    # Step 4: Return the filtered statement
    return stmt


def query_matching_test_result_attachment_rules(
    test_result: TestResult,
) -> Select[tuple[IssueTestResultAttachmentRule]]:
    stmt = select(IssueTestResultAttachmentRule)

    # Only fetch enabled rules
    stmt = stmt.where(IssueTestResultAttachmentRule.enabled)

    # Filter families
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.families,
            literal(test_result.test_execution.artefact_build.artefact.family),
        )
    )

    # Filter artefacts
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.artefacts,
            literal(test_result.test_execution.artefact_build.artefact.name),
        )
    )

    # Filter artefact_versions
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.artefact_versions,
            literal(test_result.test_execution.artefact_build.artefact.version),
        )
    )

    # Filter artefact_stages
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.artefact_stages,
            literal(test_result.test_execution.artefact_build.artefact.stage),
        )
    )

    # Filter artefact_tracks
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.artefact_tracks,
            literal(test_result.test_execution.artefact_build.artefact.track),
        )
    )

    # Filter environment_names
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.environment_names,
            literal(test_result.test_execution.environment.name),
        )
    )

    # Filter test_plans
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.test_plans,
            literal(test_result.test_execution.test_plan.name),
        )
    )

    # Filter test_case_names
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.test_case_names,
            literal(test_result.test_case.name),
        )
    )

    # Filter template_ids
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.template_ids,
            literal(test_result.test_case.template_id),
        )
    )

    # Filter test result status
    stmt = stmt.where(
        _array_empty_or_contains(
            IssueTestResultAttachmentRule.test_result_statuses,
            literal(test_result.status),
        )
    )

    # Filter execution metadata
    stmt = _filter_by_execution_metadata(stmt, test_result)

    return stmt


def apply_test_result_attachment_rules(db: Session, test_result: TestResult):
    # Fetch matching attachment rule
    attachment_rules_stmt = query_matching_test_result_attachment_rules(test_result)

    # Apply attachment rules based on creation
    attachment_rules_stmt = attachment_rules_stmt.order_by(IssueTestResultAttachmentRule.id)

    # Create a subquery
    attachment_rules_subquery = attachment_rules_stmt.subquery()

    # Create insertion statement using subquery
    insert_stmt = (
        insert(IssueTestResultAttachment)
        .from_select(
            ["issue_id", "attachment_rule_id", "test_result_id"],
            select(
                attachment_rules_subquery.c.issue_id,
                attachment_rules_subquery.c.id,
                literal(test_result.id),
            ),
        )
        .on_conflict_do_nothing()
        .returning(IssueTestResultAttachment.issue_id)
    )

    # Only newly inserted attachments count as triaged: conflicts (an issue
    # already attached, or several matching rules for the same issue) return
    # no row, so a re-applied rule does not increment the gauge again.
    inserted_issue_ids = list(dict.fromkeys(db.execute(insert_stmt).scalars().all()))
    if inserted_issue_ids:
        for issue in db.scalars(select(Issue).where(Issue.id.in_(inserted_issue_ids))).all():
            update_triaged_results_metric(test_result, issue)

    # Check if the issue has auto_rerun_enabled set and create rerun requests
    auto_rerun_rules_stmt = (
        insert(TestExecutionRerunRequest)
        .from_select(
            ["test_plan_id", "artefact_build_id", "environment_id"],
            select(
                TestExecution.test_plan_id,
                TestExecution.artefact_build_id,
                TestExecution.environment_id,
            )
            .select_from(TestExecution)
            .join(
                TestResult,
                TestResult.test_execution_id == TestExecution.id,
            )
            .join(
                IssueTestResultAttachment,
                IssueTestResultAttachment.test_result_id == TestResult.id,
            )
            .join(Issue, Issue.id == IssueTestResultAttachment.issue_id)
            .where(Issue.auto_rerun_enabled)
            .where(TestExecution.id == test_result.test_execution_id)
            .distinct(),
        )
        .on_conflict_do_nothing()
    )

    db.execute(auto_rerun_rules_stmt)
