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

import pytest
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from test_observer.common.metric_collectors import _get_base_metric_labels
from test_observer.controllers.issues.attachment_rules_logic import (
    apply_test_result_attachment_rules,
    query_matching_test_result_attachment_rules,
)
from test_observer.data_access.models import (
    Issue,
    IssueTestResultAttachmentRule,
    IssueTestResultAttachmentRuleExecutionMetadata,
    TestCase,
    TestExecution,
    TestResult,
)
from test_observer.data_access.models_enums import TestResultStatus
from tests.data_generator import DataGenerator

params_query_matching_test_result_attachment_rules: list[dict] = [
    {
        "label": "no_rules",
        "attachment_rules": [],
    },
    {
        "label": "no_criteria",
        "attachment_rules": [
            (True, {}),
        ],
    },
    {
        "label": "disabled",
        "attachment_rules": [
            (False, {"enabled": False}),
        ],
    },
    {
        "label": "match_family",
        "attachment_rules": [
            (True, {"families": ["snap"]}),
            (True, {"families": ["snap", "charm"]}),
            (False, {"families": ["charm"]}),
        ],
    },
    {
        "label": "match_environment_name",
        "attachment_rules": [
            (True, {"environment_names": ["laptop"]}),
            (True, {"environment_names": ["laptop", "desktop"]}),
            (False, {"environment_names": ["desktop"]}),
        ],
    },
    {
        "label": "match_test_plan",
        "attachment_rules": [
            (True, {"test_plans": ["Test plan"]}),
            (True, {"test_plans": ["Test plan", "other-plan"]}),
            (False, {"test_plans": ["other-plan"]}),
        ],
    },
    {
        "label": "match_test_case_name",
        "attachment_rules": [
            (True, {"test_case_names": ["camera/detect"]}),
            (True, {"test_case_names": ["camera/detect", "camera/poweroff"]}),
            (False, {"test_case_names": ["camera/poweroff"]}),
        ],
    },
    {
        "label": "match_template_id",
        "attachment_rules": [
            (True, {"template_ids": ["some-template"]}),
            (True, {"template_ids": ["some-template", "other-template"]}),
            (False, {"template_ids": ["other-template"]}),
        ],
    },
    {
        "label": "match_artefact_name",
        "attachment_rules": [
            (True, {"artefacts": ["core"]}),
            (True, {"artefacts": ["core", "other-artefact"]}),
            (False, {"artefacts": ["other-artefact"]}),
        ],
    },
    {
        "label": "match_artefact_version",
        "attachment_rules": [
            (True, {"artefact_versions": ["1.1.1"]}),
            (True, {"artefact_versions": ["1.1.1", "2.0.0"]}),
            (False, {"artefact_versions": ["2.0.0"]}),
        ],
    },
    {
        "label": "match_artefact_stage",
        "attachment_rules": [
            (True, {"artefact_stages": ["beta"]}),
            (True, {"artefact_stages": ["beta", "stable"]}),
            (False, {"artefact_stages": ["stable"]}),
        ],
    },
    {
        "label": "match_artefact_track",
        "attachment_rules": [
            (True, {"artefact_tracks": ["latest"]}),
            (True, {"artefact_tracks": ["latest", "1.0"]}),
            (False, {"artefact_tracks": ["1.0"]}),
        ],
    },
    {
        "label": "match_execution_metadata",
        "attachment_rules": [
            (True, {"execution_metadata": [("category1", "value1")]}),
            (
                True,
                {
                    "execution_metadata": [
                        ("category1", "value1"),
                        ("category2", "value1"),
                    ]
                },
            ),
            (
                True,
                {
                    "execution_metadata": [
                        ("category1", "value1"),
                        ("category1", "value3"),
                    ]
                },
            ),
            (False, {"execution_metadata": [("category1", "value3")]}),
            (
                False,
                {
                    "execution_metadata": [
                        ("category1", "value1"),
                        ("category2", "value3"),
                    ]
                },
            ),
            (False, {"execution_metadata": [("category3", "value1")]}),
        ],
    },
    {
        "label": "match_mixed",
        "attachment_rules": [
            (
                True,
                {
                    "families": ["snap"],
                    "execution_metadata": [("category1", "value1")],
                },
            ),
            (
                False,
                {
                    "families": ["charm"],
                    "execution_metadata": [("category3", "value1")],
                },
            ),
            (
                False,
                {
                    "families": ["snap"],
                    "execution_metadata": [("category3", "value1")],
                },
            ),
            (
                False,
                {
                    "families": ["charm"],
                    "execution_metadata": [("category1", "value1")],
                },
            ),
        ],
    },
]


@pytest.mark.parametrize(
    "params",
    params_query_matching_test_result_attachment_rules,
    ids=[params["label"] for params in params_query_matching_test_result_attachment_rules],
)
def test_query_matching_test_result_attachment_rules(
    params: dict,
    generator: DataGenerator,
    db_session: Session,
):
    artefact = generator.gen_artefact()
    artefact_build = generator.gen_artefact_build(artefact=artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(
        artefact_build=artefact_build,
        environment=environment,
        execution_metadata={
            "category1": [
                "value1",
                "value2",
            ],
            "category2": [
                "value1",
                "value2",
            ],
        },
    )
    test_case = generator.gen_test_case(template_id="some-template")
    test_result = generator.gen_test_result(test_case=test_case, test_execution=test_execution)
    issue = generator.gen_issue()

    expected_matched_rules = set()
    for match_expected, spec in params["attachment_rules"]:
        attachment_rule = IssueTestResultAttachmentRule(
            issue=issue,
            enabled=spec.get("enabled", True),
            test_results=spec.get("test_results", []),
            families=spec.get("families", []),
            artefacts=spec.get("artefacts", []),
            artefact_versions=spec.get("artefact_versions", []),
            artefact_stages=spec.get("artefact_stages", []),
            artefact_tracks=spec.get("artefact_tracks", []),
            environment_names=spec.get("environment_names", []),
            test_plans=spec.get("test_plans", []),
            test_case_names=spec.get("test_case_names", []),
            template_ids=spec.get("template_ids", []),
            execution_metadata=[
                IssueTestResultAttachmentRuleExecutionMetadata(category=category, value=value)
                for category, value in spec.get("execution_metadata", [])
            ],
        )
        db_session.add(attachment_rule)
        db_session.commit()
        if match_expected:
            expected_matched_rules.add(attachment_rule.id)

    attachment_rules_stmt = query_matching_test_result_attachment_rules(test_result)
    attachment_rules = db_session.scalars(attachment_rules_stmt).all()

    assert {rule.id for rule in attachment_rules} == expected_matched_rules


def test_apply_test_result_attachment_rules(
    generator: DataGenerator,
    db_session: Session,
):
    artefact = generator.gen_artefact()
    artefact_build = generator.gen_artefact_build(artefact=artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(artefact_build=artefact_build, environment=environment)
    test_case = generator.gen_test_case(template_id="some-template")
    test_result = generator.gen_test_result(test_case=test_case, test_execution=test_execution)
    issue_1 = generator.gen_issue(key="1")
    issue_2 = generator.gen_issue(key="2")
    issue_3 = generator.gen_issue(key="3")

    attachment_rules = [
        IssueTestResultAttachmentRule(issue=issue_1, template_ids=["some-template"]),
        IssueTestResultAttachmentRule(issue=issue_2, families=["charm"]),
        IssueTestResultAttachmentRule(issue=issue_3, families=["snap"]),
        IssueTestResultAttachmentRule(issue=issue_1, families=["snap"]),
    ]
    for attachment_rule in attachment_rules:
        db_session.add(attachment_rule)
    db_session.commit()

    apply_test_result_attachment_rules(db_session, test_result)

    assert {(attachment.issue_id, attachment.attachment_rule_id) for attachment in test_result.issue_attachments} == {
        (issue_1.id, attachment_rules[0].id),
        (issue_3.id, attachment_rules[2].id),
    }


def _triaged_metric_value(
    test_execution: TestExecution, test_case: TestCase, test_result: TestResult, issue: Issue
) -> float:
    labels = {
        **_get_base_metric_labels(test_execution),
        "test_name": test_case.name,
        "status": test_result.status.value,
        "issue_source": issue.source.value,
        "issue_project": issue.project,
        "issue_key": issue.key,
    }
    for metric in REGISTRY.collect():
        if metric.name == "test_observer_test_results_triaged":
            for sample in metric.samples:
                if sample.name == metric.name and all(sample.labels.get(k) == v for k, v in labels.items()):
                    return sample.value
    return 0.0


def test_apply_test_result_attachment_rules_increments_triaged_metric(
    generator: DataGenerator,
    db_session: Session,
):
    artefact = generator.gen_artefact()
    artefact_build = generator.gen_artefact_build(artefact=artefact)
    environment = generator.gen_environment()
    test_execution = generator.gen_test_execution(artefact_build=artefact_build, environment=environment)
    test_case = generator.gen_test_case(template_id="some-template")
    test_result = generator.gen_test_result(
        test_case=test_case, test_execution=test_execution, status=TestResultStatus.FAILED
    )
    issue_1 = generator.gen_issue(key="1")
    issue_2 = generator.gen_issue(key="2")

    # Two matching rules for issue_1 and one for issue_2: each issue is attached once
    for attachment_rule in [
        IssueTestResultAttachmentRule(issue=issue_1, template_ids=["some-template"]),
        IssueTestResultAttachmentRule(issue=issue_1, families=["snap"]),
        IssueTestResultAttachmentRule(issue=issue_2, families=["snap"]),
    ]:
        db_session.add(attachment_rule)
    db_session.commit()

    initial_1 = _triaged_metric_value(test_execution, test_case, test_result, issue_1)
    initial_2 = _triaged_metric_value(test_execution, test_case, test_result, issue_2)

    apply_test_result_attachment_rules(db_session, test_result)

    assert _triaged_metric_value(test_execution, test_case, test_result, issue_1) == initial_1 + 1
    assert _triaged_metric_value(test_execution, test_case, test_result, issue_2) == initial_2 + 1

    # Re-applying creates no new attachments, so the metric must not move again
    apply_test_result_attachment_rules(db_session, test_result)

    assert _triaged_metric_value(test_execution, test_case, test_result, issue_1) == initial_1 + 1
    assert _triaged_metric_value(test_execution, test_case, test_result, issue_2) == initial_2 + 1
