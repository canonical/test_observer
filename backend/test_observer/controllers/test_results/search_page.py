# Copyright 2026 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License version 3, as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

import base64
import binascii
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Security
from pydantic import HttpUrl
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, joinedload, load_only, raiseload, selectinload

from test_observer.common.config import MAX_RESULT_PAGE_LIMIT
from test_observer.common.constants import QueryValue
from test_observer.common.enums import Permission
from test_observer.common.permissions import permission_checker
from test_observer.controllers.execution_metadata.models import ExecutionMetadata
from test_observer.data_access.models import (
    Artefact,
    ArtefactBuild,
    Environment,
    Issue,
    IssueTestResultAttachment,
    TestCase,
    TestExecution,
    TestExecutionMetadata,
    TestPlan,
    TestResult,
    User,
)
from test_observer.data_access.models_enums import TestExecutionStatus, TestResultStatus
from test_observer.data_access.setup import get_db

from .filter_test_results import filter_test_results, newer_execution_exists, rerun_request_exists
from .search_page_models import (
    SearchPageArtefact,
    SearchPageArtefactBuild,
    SearchPageDetailsArtefact,
    SearchPageDetailsArtefactBuild,
    SearchPageDetailsIssue,
    SearchPageDetailsIssueAttachment,
    SearchPageDetailsResponse,
    SearchPageDetailsTestExecution,
    SearchPageDetailsTestResult,
    SearchPageEnvironment,
    SearchPageExecutionMetadata,
    SearchPageIssueSummary,
    SearchPageReviewer,
    SearchPageTestExecution,
    SearchPageTestResult,
    TestResultSearchPage,
    TestResultSearchPageRow,
)
from .shared_models import TestResultSearchFilters

router = APIRouter(tags=["test-results"])


@router.get(
    "/search-page",
    summary="List SvelteKit Search-page test results",
    description=(
        "This is a Search-page-specific endpoint for the Test Observer SvelteKit Search page. It returns "
        "the bounded row projection and exact count required by that page's grid; it is "
        "not a general-purpose test-result search API. Other consumers should use "
        "`GET /v1/test-results`, the established general test-result search endpoint.\n\n"
        "Repeated list values are exact-match ORs; distinct filters are ANDed. An explicit "
        "empty `artefact_stages=` matches an empty stage. Issue and reviewer filters accept "
        "positive IDs or a sole `any`/`none` sentinel. Execution metadata uses repeated "
        "Base64 UTF-8 `category:value` pairs, ORed within each category and ANDed across "
        "categories. Optional booleans use canonical lowercase `true`/`false`. `count` is "
        "exact and independent of the requested page. It is null when `include_count` is "
        "false. Unsupported query keys and invalid date ranges are rejected instead of "
        "being silently ignored."
    ),
    response_model=TestResultSearchPage,
    dependencies=[Security(permission_checker, scopes=[Permission.view_test])],
)
def get_test_results_search_page(
    request: Request,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_RESULT_PAGE_LIMIT, description="Maximum number of results to return"),
    ] = 50,
    offset: Annotated[int, Query(ge=0, description="Number of results to skip")] = 0,
    include_count: Annotated[
        bool,
        Query(description="Include the exact total count; null is returned when false"),
    ] = True,
    families: Annotated[list[str] | None, Query(description="Exact artefact family values; repeat for OR")] = None,
    artefact_ids: Annotated[list[int] | None, Query(description="Exact artefact IDs; repeat for OR")] = None,
    test_result_statuses: Annotated[
        list[TestResultStatus] | None,
        Query(description="Exact result status values; repeat for OR"),
    ] = None,
    artefacts: Annotated[list[str] | None, Query(description="Exact artefact names; repeat for OR")] = None,
    artefact_versions: Annotated[list[str] | None, Query(description="Exact artefact versions; repeat for OR")] = None,
    artefact_stages: Annotated[
        list[str] | None,
        Query(description="Exact artefact stages; repeat for OR; an empty value matches an empty stage"),
    ] = None,
    artefact_tracks: Annotated[list[str] | None, Query(description="Exact artefact tracks; repeat for OR")] = None,
    artefact_is_archived: Annotated[
        bool | None,
        Query(description="Filter by whether the artefact is archived; use lowercase true or false"),
    ] = None,
    environments: Annotated[list[str] | None, Query(description="Exact environment names; repeat for OR")] = None,
    test_cases: Annotated[list[str] | None, Query(description="Exact test case names; repeat for OR")] = None,
    test_plans: Annotated[list[str] | None, Query(description="Exact test plan names; repeat for OR")] = None,
    test_execution_statuses: Annotated[
        list[TestExecutionStatus] | None,
        Query(description="Exact execution status values; repeat for OR"),
    ] = None,
    rerun_is_requested: Annotated[
        bool | None,
        Query(description="Filter by whether a rerun is requested for the execution group"),
    ] = None,
    execution_is_latest: Annotated[
        bool | None,
        Query(description="Filter using the existing execution-group latest-ID semantics"),
    ] = None,
    template_ids: Annotated[list[str] | None, Query(description="Exact test case template IDs; repeat for OR")] = None,
    issues: Annotated[
        list[str] | None,
        Query(description="Positive issue IDs (repeat for OR), or a sole any/none attachment sentinel"),
    ] = None,
    reviewer_ids: Annotated[
        list[str] | None,
        Query(description="Positive reviewer IDs (repeat for OR), or a sole any/none sentinel"),
    ] = None,
    execution_metadata: Annotated[
        list[str] | None,
        Query(description="Base64 UTF-8 category:value pairs; repeat for OR within a category"),
    ] = None,
    from_date: Annotated[datetime | None, Query(description="Inclusive UTC lower bound on result created_at")] = None,
    until_date: Annotated[datetime | None, Query(description="Inclusive UTC upper bound on result created_at")] = None,
    db: Session = Depends(get_db),
) -> TestResultSearchPage:
    """Return a bounded, server-filtered page for the SvelteKit Search UI only.

    Repeated list values are exact-match ORs; distinct filters are ANDed. An explicit empty
    ``artefact_stages=`` matches an empty stage. Issue and reviewer filters accept positive IDs
    or a sole ``any``/``none`` sentinel. Execution metadata uses repeated Base64 UTF-8
    ``category:value`` pairs, ORed within each category and ANDed across categories. Optional
    booleans use canonical lowercase ``true``/``false``. ``count`` is exact and independent of
    the requested page. It is null when ``include_count`` is false. Unsupported query keys and
    invalid date ranges are rejected instead of being silently ignored.

    This row projection is not a general-purpose test-result search API. Other consumers
    should use GET /v1/test-results.
    """
    supported_keys = {
        "limit",
        "offset",
        "include_count",
        "families",
        "artefact_ids",
        "test_result_statuses",
        "artefacts",
        "artefact_versions",
        "artefact_stages",
        "artefact_tracks",
        "artefact_is_archived",
        "environments",
        "test_cases",
        "test_plans",
        "test_execution_statuses",
        "rerun_is_requested",
        "execution_is_latest",
        "template_ids",
        "issues",
        "reviewer_ids",
        "execution_metadata",
        "from_date",
        "until_date",
    }
    unknown_keys = sorted(set(request.query_params.keys()) - supported_keys)
    if unknown_keys:
        raise HTTPException(status_code=422, detail=f"Unsupported query parameter(s): {', '.join(unknown_keys)}")
    scalar_keys = (
        "limit",
        "offset",
        "include_count",
        "artefact_is_archived",
        "rerun_is_requested",
        "execution_is_latest",
        "from_date",
        "until_date",
    )

    for key in scalar_keys:
        if len(request.query_params.getlist(key)) > 1:
            raise HTTPException(status_code=422, detail=f"Provide at most one {key} value")

    for key in ("artefact_is_archived", "rerun_is_requested", "execution_is_latest"):
        values = request.query_params.getlist(key)
        if values and values[0] not in {"true", "false"}:
            raise HTTPException(status_code=422, detail=f"{key} must be lowercase true or false")

    def as_utc(value: datetime | None, name: str) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise HTTPException(status_code=422, detail=f"{name} must include a UTC offset")
        return value.astimezone(UTC)

    from_utc = as_utc(from_date, "from_date")
    until_utc = as_utc(until_date, "until_date")
    if from_utc is not None and until_utc is not None and from_utc > until_utc:
        raise HTTPException(status_code=422, detail="from_date must not be after until_date")

    list_values = {
        "artefacts": artefacts,
        "artefact_versions": artefact_versions,
        "artefact_stages": artefact_stages,
        "artefact_tracks": artefact_tracks,
        "environments": environments,
        "test_cases": test_cases,
        "test_plans": test_plans,
        "template_ids": template_ids,
    }
    if any(
        value.strip() == "" and not (key == "artefact_stages" and value == "")
        for key, values in list_values.items()
        for value in (values or [])
    ):
        raise HTTPException(status_code=422, detail="Filter values must not be empty")

    def parse_id_filter(
        name: str,
        parsed_values: list[str] | None,
    ) -> list[int] | Literal[QueryValue.ANY, QueryValue.NONE]:
        raw_values = request.query_params.getlist(name)
        if not raw_values:
            return []
        if parsed_values is None or parsed_values != raw_values:
            raise HTTPException(status_code=422, detail=f"Invalid {name} filter values")
        values = parsed_values
        if values == ["any"]:
            return QueryValue.ANY
        if values == ["none"]:
            return QueryValue.NONE
        if any(value in {"any", "none"} for value in values):
            raise HTTPException(status_code=422, detail=f"{name} any/none must be the sole value")
        parsed: list[int] = []
        for value in values:
            if not value.isascii() or not value.isdecimal() or value.startswith("0") or len(value) > 10:
                raise HTTPException(status_code=422, detail=f"{name} values must be positive integer IDs")
            identifier = int(value)
            if identifier <= 0 or identifier > 2_147_483_647:
                raise HTTPException(status_code=422, detail=f"{name} values must be positive supported integer IDs")
            parsed.append(identifier)
        return list(dict.fromkeys(parsed))

    def parse_metadata(values: list[str] | None) -> dict[str, list[str]]:
        metadata: dict[str, list[str]] = {}
        for item in values or []:
            if item.count(":") != 1:
                raise HTTPException(status_code=422, detail="execution_metadata must use base64 category:value pairs")
            encoded_category, encoded_value = item.split(":", 1)
            try:
                category_bytes = base64.b64decode(encoded_category, validate=True)
                value_bytes = base64.b64decode(encoded_value, validate=True)
                if (
                    base64.b64encode(category_bytes).decode("ascii") != encoded_category
                    or base64.b64encode(value_bytes).decode("ascii") != encoded_value
                ):
                    raise ValueError("noncanonical base64")
                category = category_bytes.decode("utf-8")
                value = value_bytes.decode("utf-8")
            except (binascii.Error, UnicodeDecodeError, ValueError) as error:
                raise HTTPException(
                    status_code=422,
                    detail="execution_metadata must contain canonical base64 UTF-8",
                ) from error
            if not (1 <= len(category) <= 200 and 1 <= len(value) <= 200):
                raise HTTPException(
                    status_code=422,
                    detail="execution_metadata categories and values must contain 1–200 characters",
                )
            bucket = metadata.setdefault(category, [])
            if value not in bucket:
                bucket.append(value)
        return metadata

    parsed_issues = parse_id_filter("issues", issues)
    parsed_reviewers = parse_id_filter("reviewer_ids", reviewer_ids)
    metadata_values = ExecutionMetadata(parse_metadata(execution_metadata))

    filters = TestResultSearchFilters(
        families=families or [],
        artefact_ids=artefact_ids or [],
        test_result_statuses=test_result_statuses or [],
        artefacts=artefacts or [],
        artefact_versions=artefact_versions or [],
        artefact_stages=artefact_stages or [],
        artefact_tracks=artefact_tracks or [],
        artefact_is_archived=artefact_is_archived,
        environments=environments or [],
        test_cases=test_cases or [],
        template_ids=template_ids or [],
        test_plans=test_plans or [],
        execution_metadata=metadata_values,
        issues=parsed_issues,
        test_execution_statuses=test_execution_statuses or [],
        reviewer_ids=parsed_reviewers,
        rerun_is_requested=rerun_is_requested,
        execution_is_latest=execution_is_latest,
        from_date=from_utc,
        until_date=until_utc,
    )

    count = None
    count_query = filter_test_results(
        select(func.count()).select_from(TestResult),
        filters.model_copy(update={"offset": None, "limit": None}),
    )
    if include_count:
        count = db.execute(count_query).scalar_one()

    rerun_flag = (
        select(rerun_request_exists())
        .select_from(TestExecution)
        .where(TestExecution.id == TestResult.test_execution_id)
        .correlate(TestResult)
        .scalar_subquery()
    )
    latest_flag = (
        select(~newer_execution_exists())
        .select_from(TestExecution)
        .where(TestExecution.id == TestResult.test_execution_id)
        .correlate(TestResult)
        .scalar_subquery()
    )
    stmt = (
        filter_test_results(
            select(TestResult, rerun_flag, latest_flag),
            filters.model_copy(update={"offset": offset, "limit": limit}),
        )
        .options(
            load_only(
                TestResult.id,
                TestResult.created_at,
                TestResult.status,
                TestResult.test_case_id,
                TestResult.test_execution_id,
                raiseload=True,
            ),
            joinedload(TestResult.test_case).load_only(
                TestCase.id,
                TestCase.name,
                TestCase.category,
                TestCase.template_id,
                raiseload=True,
            ),
            joinedload(TestResult.test_execution)
            .load_only(
                TestExecution.id,
                TestExecution.status,
                TestExecution.artefact_build_id,
                TestExecution.environment_id,
                TestExecution.test_plan_id,
                raiseload=True,
            )
            .joinedload(TestExecution.environment)
            .load_only(
                Environment.id,
                Environment.name,
                raiseload=True,
            ),
            joinedload(TestResult.test_execution)
            .joinedload(TestExecution.test_plan)
            .load_only(TestPlan.id, TestPlan.name, raiseload=True),
            joinedload(TestResult.test_execution)
            .joinedload(TestExecution.artefact_build)
            .load_only(
                ArtefactBuild.id,
                ArtefactBuild.artefact_id,
                ArtefactBuild.architecture,
                raiseload=True,
            )
            .joinedload(ArtefactBuild.artefact)
            .load_only(
                Artefact.id,
                Artefact.name,
                Artefact.version,
                Artefact.track,
                Artefact.family,
                Artefact.stage,
                Artefact.archived,
                raiseload=True,
            ),
            joinedload(TestResult.test_execution)
            .selectinload(TestExecution.execution_metadata)
            .load_only(
                TestExecutionMetadata.id,
                TestExecutionMetadata.category,
                TestExecutionMetadata.value,
                raiseload=True,
            ),
            joinedload(TestResult.test_execution)
            .joinedload(TestExecution.artefact_build)
            .joinedload(ArtefactBuild.artefact)
            .selectinload(Artefact.reviewers)
            .load_only(
                User.id,
                User.name,
                User.launchpad_handle,
                raiseload=True,
            ),
            selectinload(TestResult.issue_attachments)
            .load_only(
                IssueTestResultAttachment.id,
                IssueTestResultAttachment.test_result_id,
                IssueTestResultAttachment.issue_id,
                raiseload=True,
            )
            .selectinload(IssueTestResultAttachment.issue)
            .load_only(
                Issue.id,
                Issue.key,
                Issue.title,
                raiseload=True,
            ),
            raiseload("*"),
        )
        .order_by(desc(TestResult.created_at), desc(TestResult.id))
    )
    results = db.execute(stmt).all()

    return TestResultSearchPage(
        count=count,
        limit=limit,
        offset=offset,
        test_results=[
            TestResultSearchPageRow(
                test_result=SearchPageTestResult(
                    id=result.id,
                    created_at=result.created_at,
                    name=result.test_case.name,
                    category=result.test_case.category,
                    template_id=result.test_case.template_id,
                    status=result.status,
                    issues=[
                        SearchPageIssueSummary(
                            id=attachment.issue.id,
                            key=attachment.issue.key,
                            title=attachment.issue.title,
                        )
                        for attachment in sorted(
                            result.issue_attachments,
                            key=lambda item: (item.issue.key, item.issue.title, item.issue.id),
                        )
                    ],
                ),
                test_execution=SearchPageTestExecution(
                    id=result.test_execution.id,
                    status=result.test_execution.status,
                    environment=SearchPageEnvironment(
                        name=result.test_execution.environment.name,
                    ),
                    test_plan=result.test_execution.test_plan.name,
                    rerun_is_requested=rerun_is_requested,
                    execution_is_latest=execution_is_latest,
                    execution_metadata=[
                        SearchPageExecutionMetadata(category=metadata.category, value=metadata.value)
                        for metadata in sorted(
                            result.test_execution.execution_metadata,
                            key=lambda item: (item.category, item.value),
                        )
                    ],
                ),
                artefact=SearchPageArtefact(
                    id=result.test_execution.artefact_build.artefact.id,
                    name=result.test_execution.artefact_build.artefact.name,
                    version=result.test_execution.artefact_build.artefact.version,
                    track=result.test_execution.artefact_build.artefact.track,
                    family=result.test_execution.artefact_build.artefact.family,
                    stage=result.test_execution.artefact_build.artefact.stage,
                    archived=result.test_execution.artefact_build.artefact.archived,
                    reviewers=[
                        SearchPageReviewer(
                            id=reviewer.id,
                            name=reviewer.name,
                            launchpad_handle=reviewer.launchpad_handle,
                        )
                        for reviewer in sorted(
                            result.test_execution.artefact_build.artefact.reviewers,
                            key=lambda item: (item.name.casefold(), item.id),
                        )
                    ],
                ),
                artefact_build=SearchPageArtefactBuild(
                    architecture=result.test_execution.artefact_build.architecture,
                ),
            )
            for result, rerun_is_requested, execution_is_latest in results
        ],
    )


@router.get(
    "/search-page/{test_result_id}",
    summary="Load SvelteKit Search-page result details",
    description=(
        "This is a Search-page-specific companion used on demand by the Test "
        "Observer SvelteKit Search page's Details modal. It is not a general-purpose "
        "test-result resource or search endpoint. For general test-result searches, use "
        "`GET /v1/test-results`."
    ),
    response_model=SearchPageDetailsResponse,
    dependencies=[Security(permission_checker, scopes=[Permission.view_test])],
)
def get_search_page_result_details(
    test_result_id: Annotated[int, Path(gt=0)],
    db: Session = Depends(get_db),
) -> SearchPageDetailsResponse:
    """Load Details on demand for the SvelteKit Search page only.

    This is not a general-purpose test-result resource endpoint. General API consumers
    should use GET /v1/test-results for result searches.
    """
    execution_loader = selectinload(TestResult.test_execution).load_only(
        TestExecution.id,
        TestExecution.status,
        TestExecution.created_at,
        TestExecution.environment_id,
        TestExecution.test_plan_id,
        TestExecution.artefact_build_id,
        raiseload=True,
    )
    artefact_build_loader = execution_loader.selectinload(TestExecution.artefact_build).load_only(
        ArtefactBuild.id,
        ArtefactBuild.architecture,
        ArtefactBuild.artefact_id,
        raiseload=True,
    )
    artefact_loader = artefact_build_loader.selectinload(ArtefactBuild.artefact).load_only(
        Artefact.id,
        Artefact.name,
        Artefact.version,
        Artefact.track,
        Artefact.family,
        raiseload=True,
    )
    result = db.execute(
        select(TestResult)
        .where(TestResult.id == test_result_id)
        .options(
            load_only(
                TestResult.id,
                TestResult.status,
                TestResult.io_log,
                TestResult.test_case_id,
                TestResult.test_execution_id,
                raiseload=True,
            ),
            selectinload(TestResult.test_case).load_only(
                TestCase.id,
                TestCase.name,
                TestCase.category,
                TestCase.template_id,
                raiseload=True,
            ),
            selectinload(TestResult.issue_attachments)
            .load_only(
                IssueTestResultAttachment.id,
                IssueTestResultAttachment.test_result_id,
                IssueTestResultAttachment.issue_id,
                raiseload=True,
            )
            .selectinload(IssueTestResultAttachment.issue)
            .load_only(
                Issue.id,
                Issue.source,
                Issue.project,
                Issue.key,
                Issue.title,
                Issue.status,
                raiseload=True,
            ),
            execution_loader,
            execution_loader.selectinload(TestExecution.environment).load_only(
                Environment.id,
                Environment.name,
                raiseload=True,
            ),
            execution_loader.selectinload(TestExecution.test_plan).load_only(
                TestPlan.id,
                TestPlan.name,
                raiseload=True,
            ),
            execution_loader.selectinload(TestExecution.execution_metadata).load_only(
                TestExecutionMetadata.id,
                TestExecutionMetadata.category,
                TestExecutionMetadata.value,
                raiseload=True,
            ),
            artefact_build_loader,
            artefact_loader,
            raiseload("*"),
        )
    ).scalar_one_or_none()
    if result is None:
        raise HTTPException(status_code=404, detail="Test result not found")

    execution = result.test_execution
    artefact_build = execution.artefact_build
    artefact = artefact_build.artefact
    return SearchPageDetailsResponse(
        test_result=SearchPageDetailsTestResult(
            id=result.id,
            name=result.test_case.name,
            category=result.test_case.category,
            template_id=result.test_case.template_id,
            status=result.status,
            io_log=result.io_log,
            issues=[
                SearchPageDetailsIssueAttachment(
                    issue=SearchPageDetailsIssue(
                        id=attachment.issue.id,
                        source=attachment.issue.source,
                        project=attachment.issue.project,
                        key=attachment.issue.key,
                        title=attachment.issue.title,
                        status=attachment.issue.status,
                        url=HttpUrl(attachment.issue.url),
                    )
                )
                for attachment in result.issue_attachments
            ],
        ),
        test_execution=SearchPageDetailsTestExecution(
            id=execution.id,
            status=execution.status,
            environment=SearchPageEnvironment(name=execution.environment.name),
            test_plan=execution.test_plan.name,
            created_at=execution.created_at,
            execution_metadata=ExecutionMetadata.from_rows(execution.execution_metadata),
        ),
        artefact=SearchPageDetailsArtefact(
            id=artefact.id,
            name=artefact.name,
            version=artefact.version,
            track=artefact.track,
            family=artefact.family,
        ),
        artefact_build=SearchPageDetailsArtefactBuild(architecture=artefact_build.architecture),
    )
