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

from fastapi import Depends, HTTPException, Security
from sqlalchemy.orm import Session

from test_observer.common.enums import Permission
from test_observer.common.permissions import permission_checker
from test_observer.controllers.artefacts.models import (
    TestExecutionRelevantLinkCreate,
    TestExecutionRelevantLinkResponse,
)
from test_observer.data_access.models import TestExecution
from test_observer.data_access.repository import (
    create_test_execution_relevant_link,
)
from test_observer.data_access.setup import get_db

from .router import router


@router.post(
    "/{id}/links",
    response_model=TestExecutionRelevantLinkResponse,
    dependencies=[Security(permission_checker, scopes=[Permission.change_test])],
)
def post_link(id: int, request: TestExecutionRelevantLinkCreate, db: Session = Depends(get_db)):
    test_execution = db.get(TestExecution, id)
    if test_execution is None:
        raise HTTPException(status_code=404, detail="TestExecution not found")
    return create_test_execution_relevant_link(db, id, request.label, request.url)


@router.delete(
    "/{id}/links/{link_id}",
    status_code=204,
    dependencies=[Security(permission_checker, scopes=[Permission.change_test])],
)
def delete_link(id: int, link_id: int, db: Session = Depends(get_db)):
    test_execution = db.get(TestExecution, id)
    if test_execution is None:
        raise HTTPException(status_code=404, detail="TestExecution not found")

    link = next(
        (link for link in test_execution.relevant_links if link.id == link_id),
        None,
    )
    if link is None:
        raise HTTPException(status_code=404, detail="Link not found")

    db.delete(link)
    db.commit()
