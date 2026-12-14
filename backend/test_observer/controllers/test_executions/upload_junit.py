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

from collections import Counter

from fastapi import Depends, HTTPException, Request, Security
from pydantic import BaseModel
from sqlalchemy.orm import Session

from test_observer.common.enums import Permission
from test_observer.common.metric_collectors import update_execution_metadata_metric
from test_observer.common.permissions import permission_checker
from test_observer.controllers.execution_metadata.models import ExecutionMetadata
from test_observer.data_access.models_enums import TestResultStatus
from test_observer.data_access.setup import get_db

from .junit import JUnitParseError, parse_junit
from .post_results import lock_test_execution, upsert_test_results
from .router import router
from .test_execution import add_execution_metadata

MAX_JUNIT_BYTES = 32 * 1024 * 1024
# Documentation only: the endpoint reads the raw body whatever Content-Type is sent
JUNIT_MEDIA_TYPES = ["application/xml", "text/xml"]


async def read_junit_body(request: Request) -> bytes:
    """Read the request body, rejecting it with 413 as soon as it exceeds the limit."""
    too_large = HTTPException(status_code=413, detail=f"JUnit XML is limited to {MAX_JUNIT_BYTES} bytes")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_JUNIT_BYTES:
        raise too_large

    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_JUNIT_BYTES:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)


class JUnitUploadResponse(BaseModel):
    test_results: int
    passed: int
    failed: int
    skipped: int
    execution_metadata_categories: int
    execution_metadata_values: int
    truncated: int
    warnings: list[str]


@router.post(
    "/{id}/junit",
    summary="Upload JUnit",
    response_model=JUnitUploadResponse,
    dependencies=[Security(permission_checker, scopes=[Permission.change_test])],
    responses={413: {"description": "The JUnit XML is larger than 32 MiB"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                media_type: {
                    "schema": {
                        "type": "string",
                        "contentMediaType": media_type,
                        "description": "JUnit XML document",
                        "title": "Body",
                    }
                }
                for media_type in JUNIT_MEDIA_TYPES
            },
        }
    },
)
def upload_junit(
    id: int,
    body: bytes = Depends(read_junit_body),
    db: Session = Depends(get_db),
):
    """Record the results and testsuite properties of a JUnit XML file.

    Accepts a `testsuites` or `testsuite` root, as written by pytest `--junitxml`. The XML
    is sent as the request body; the file is not stored. Results are merged per test case
    and the execution's other results are left alone.

    Each testcase becomes a test result: `name` is the test case name, `classname` the
    template ID and the enclosing testsuite `name` the category. The status is FAILED
    with a `failure` or `error`, otherwise SKIPPED with `skipped`, otherwise PASSED. The
    `message` attributes are joined as the comment and `system-out` as the io_log.

    Each testsuite `property` is added as execution metadata, verbatim: its name is the
    category and its `value` (or text) a value. A repeated name adds several values.
    Testcase properties are ignored.

    Limits: the XML is at most 32 MiB (413 otherwise); `comment` and `io_log` keep their
    last 65536 and 262144 characters, with a truncation marker line; metadata names and
    values must be 1-200 characters. Anything truncated or skipped is reported in `warnings`.
    """
    try:
        parsed = parse_junit(body)
    except JUnitParseError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    test_execution = lock_test_execution(db, id)

    # Attach the metadata first so attachment rules matching on it apply to the new results
    execution_metadata = ExecutionMetadata(parsed.execution_metadata)
    added_metadata = add_execution_metadata(test_execution, execution_metadata, db)
    if added_metadata.to_rows():
        update_execution_metadata_metric(test_execution, added_metadata)
        # The metadata inserts leave the loaded relationship stale
        db.expire(test_execution, ["execution_metadata"])

    upsert_test_results(db, test_execution, parsed.test_results)

    db.commit()

    counts = Counter(result.status for result in parsed.test_results)

    return JUnitUploadResponse(
        test_results=len(parsed.test_results),
        passed=counts[TestResultStatus.PASSED],
        failed=counts[TestResultStatus.FAILED],
        skipped=counts[TestResultStatus.SKIPPED],
        execution_metadata_categories=len(parsed.execution_metadata),
        execution_metadata_values=sum(len(v) for v in parsed.execution_metadata.values()),
        truncated=parsed.truncated,
        warnings=parsed.warnings,
    )
