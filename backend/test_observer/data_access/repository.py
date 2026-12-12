# Copyright 2023 Canonical Ltd.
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
# SPDX-FileCopyrightText: Copyright 2023 Canonical Ltd.
# SPDX-License-Identifier: AGPL-3.0-only

"""Services for working with objects from DB"""

from collections.abc import Iterable
from typing import Any

from pydantic import HttpUrl
from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, NoResultFound
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.orm.attributes import set_committed_value

from .errors import postgres_error_details
from .models import (
    Artefact,
    ArtefactBuild,
    DataModel,
    Environment,
    Family,
    TestCase,
    TestExecution,
    TestExecutionRelevantLink,
)


def get_families(session: Session) -> list[Family]:
    return list(session.scalars(select(Family).order_by(Family.name)))


def create_family(session: Session, name: str) -> Family:
    family = Family(name=name)
    session.add(family)
    return family


def get_artefacts_by_family(
    session: Session,
    family: str,
    load_environment_reviews: bool = False,
    load_builds: bool = False,
    order_by_columns: Iterable[Any] | None = None,
) -> list[Artefact]:
    """
    Get the most recent instance of every artefact belonging to a given family

    :session: DB session
    :family: name of the family
    :load_environment_reviews: whether to eagerly load each build's environment reviews
    :load_builds: whether to eagerly load each artefact's builds
    :order_by_columns: optional columns to order the results by
    :return: list of Artefacts
    """
    # TODO(raul): remove later in TO-416
    if family == "charm":
        # For charm family, only filter by archived status
        query = session.query(Artefact).filter(Artefact.family == family, Artefact.archived.is_(False))
    else:
        base_query = (
            session.query(
                Artefact.stage,
                Artefact.name,
                func.max(Artefact.created_at).label("max_created"),
            )
            .filter(Artefact.family == family, Artefact.archived.is_(False))
            .group_by(Artefact.stage, Artefact.name)
        )

        match family:
            case "snap":
                subquery = (
                    base_query.add_columns(Artefact.track, Artefact.branch)
                    .group_by(Artefact.track, Artefact.branch)
                    .subquery()
                )

                query = session.query(Artefact).join(
                    subquery,
                    and_(
                        Artefact.stage == subquery.c.stage,
                        Artefact.name == subquery.c.name,
                        Artefact.created_at == subquery.c.max_created,
                        Artefact.track == subquery.c.track,
                        Artefact.branch == subquery.c.branch,
                    ),
                )

            case "deb":
                subquery = (
                    base_query.add_columns(Artefact.repo, Artefact.series, Artefact.source)
                    .group_by(Artefact.repo, Artefact.series, Artefact.source)
                    .subquery()
                )

                query = session.query(Artefact).join(
                    subquery,
                    and_(
                        Artefact.stage == subquery.c.stage,
                        Artefact.name == subquery.c.name,
                        Artefact.created_at == subquery.c.max_created,
                        Artefact.repo == subquery.c.repo,
                        Artefact.series == subquery.c.series,
                        Artefact.source == subquery.c.source,
                    ),
                )

            case "image":
                subquery = (
                    base_query.add_columns(Artefact.os, Artefact.release)
                    .group_by(Artefact.os, Artefact.release)
                    .subquery()
                )

                query = session.query(Artefact).join(
                    subquery,
                    and_(
                        Artefact.stage == subquery.c.stage,
                        Artefact.name == subquery.c.name,
                        Artefact.created_at == subquery.c.max_created,
                        Artefact.os == subquery.c.os,
                        Artefact.release == subquery.c.release,
                    ),
                )

            case "solution":
                subquery = (
                    base_query.add_columns(Artefact.source, Artefact.track)
                    .group_by(Artefact.source, Artefact.track)
                    .subquery()
                )

                query = session.query(Artefact).join(
                    subquery,
                    and_(
                        Artefact.stage == subquery.c.stage,
                        Artefact.name == subquery.c.name,
                        Artefact.created_at == subquery.c.max_created,
                        Artefact.source == subquery.c.source,
                        Artefact.track == subquery.c.track,
                    ),
                )

            case _:
                subquery = base_query.subquery()

                query = session.query(Artefact).join(
                    subquery,
                    and_(
                        Artefact.family == family,
                        Artefact.archived.is_(False),
                        Artefact.stage == subquery.c.stage,
                        Artefact.name == subquery.c.name,
                        Artefact.created_at == subquery.c.max_created,
                    ),
                )

    if load_environment_reviews:
        query = query.options(selectinload(Artefact.builds).selectinload(ArtefactBuild.environment_reviews))
    elif load_builds:
        query = query.options(joinedload(Artefact.builds))

    if order_by_columns:
        query = query.order_by(*order_by_columns)

    return query.all()


def populate_expected_environment_status(session: Session, artefacts: Iterable[Artefact]) -> None:
    artefacts_by_id = {artefact.id: artefact for artefact in artefacts}
    artefact_ids = list(artefacts_by_id)
    if not artefact_ids:
        return

    expected_environments_by_artefact: dict[int, list[Environment]] = {artefact_id: [] for artefact_id in artefact_ids}
    expected_environment_rows = session.execute(
        select(Artefact.id, Environment)
        .join(Artefact.expected_environments)
        .where(Artefact.id.in_(artefact_ids))
        .order_by(Artefact.id, Environment.name, Environment.architecture)
    ).all()
    artefact_ids_with_expectations: set[int] = set()
    for artefact_id, environment in expected_environment_rows:
        expected_environments_by_artefact[artefact_id].append(environment)
        artefact_ids_with_expectations.add(artefact_id)

    for artefact_id, artefact in artefacts_by_id.items():
        set_committed_value(artefact, "expected_environments", expected_environments_by_artefact[artefact_id])
        object.__setattr__(artefact, "_missing_expected_environments_cache", [])

    if not artefact_ids_with_expectations:
        return

    latest_builds = (
        select(
            ArtefactBuild.id.label("build_id"),
            ArtefactBuild.artefact_id.label("artefact_id"),
            func.row_number()
            .over(
                partition_by=(ArtefactBuild.artefact_id, ArtefactBuild.architecture),
                order_by=ArtefactBuild.revision.desc().nullslast(),
            )
            .label("build_rank"),
        )
        .where(ArtefactBuild.artefact_id.in_(artefact_ids_with_expectations))
        .subquery()
    )
    tested_environment_rows = session.execute(
        select(latest_builds.c.artefact_id, TestExecution.environment_id)
        .select_from(latest_builds)
        .join(TestExecution, TestExecution.artefact_build_id == latest_builds.c.build_id)
        .where(latest_builds.c.build_rank == 1)
        .distinct()
    ).all()
    tested_environment_ids_by_artefact: dict[int, set[int]] = {
        artefact_id: set() for artefact_id in artefact_ids_with_expectations
    }
    for artefact_id, environment_id in tested_environment_rows:
        tested_environment_ids_by_artefact[artefact_id].add(environment_id)

    for artefact_id in artefact_ids_with_expectations:
        artefact = artefacts_by_id[artefact_id]
        expected_environments = expected_environments_by_artefact[artefact_id]
        object.__setattr__(
            artefact,
            "_missing_expected_environments_cache",
            [
                environment
                for environment in expected_environments
                if environment.id not in tested_environment_ids_by_artefact[artefact_id]
            ],
        )


def get_or_create(
    db: Session,
    model: type[DataModel],
    filter_kwargs: dict,
    creation_kwargs: dict | None = None,
) -> DataModel:
    """
    Creates an object if it doesn't exist, otherwise returns the existing one.

    To ensure atomicity, this function does NOT commit the transaction.
    The caller is responsible for committing the session when appropriate.

    WARNING: Be cautious when filtering by nullable fields that have unique constraints,
    as PostgreSQL allows multiple NULL values in unique constraints. This can cause
    queries like filter_by(field=None) to match multiple records and return an
    arbitrary one. If you need to create records with NULL unique fields, create
    them directly instead of using get_or_create.

    :db: DB session
    :model: model to create e.g. Stage, Family, Artefact
    :filter_kwargs: arguments to pass to the model when querying and creating
    :creation_kwargs: extra arguments to pass to the model when creating only
    """

    # A previous version of this function would always try to create a new instance
    # and only query for the existing one if there was an IntegrityError.
    # This filled the PostgreSQL logs with errors on nearly every call,
    # which made the logs very noisy.
    # Example log message:

    # <timestamp> STATEMENT:  INSERT INTO <table> (<fields>) VALUES (<values>) RETURNING <outputs> # noqa: E501
    # <timestamp> ERROR:  duplicate key value violates unique constraint "<key>"
    # <timestamp> DETAIL:  Key (<key>)=(<value>) already exists.

    # We now check for the instance first to avoid this
    instance = db.query(model).filter_by(**filter_kwargs).first()
    if instance:
        return instance

    creation_kwargs = creation_kwargs or {}
    instance = model(**filter_kwargs, **creation_kwargs)

    # The instance did not exist when we queried,
    # but it might have been created by another process before we try to add it.
    # Thus, we still need to catch the IntegrityError
    # and query for the instance in that case, but this should be much rarer
    insert_started = False
    try:
        # Attempt to add and commit the new instance
        # Use a nested transaction to avoid rolling back the entire session
        with db.begin_nested():
            db.add(instance)
            insert_started = True
            # Ensure the INSERT is executed immediately
            # to catch IntegrityError here if it occurs
            db.flush()
    except DBAPIError as error:
        if not insert_started or postgres_error_details(error)[0] != "23505":
            raise
        # Query and return the existing instance
        try:
            instance = db.query(model).filter_by(**filter_kwargs).one()
        except NoResultFound:
            raise error from None

    return instance


def get_or_create_test_case(
    db: Session,
    *,
    name: str,
    family: str,
    category: str,
    template_id: str = "",
) -> TestCase:
    """
    Return the test case for ``(name, family)``.

    During a rolling upgrade, instances running the previous code keep inserting
    test cases with a NULL family. The expand migration keeps those legacy rows
    unique by name. Claim such a row for this execution's family instead of
    creating a sibling, so results are not split across two test cases. Callers
    still update category/template_id on the returned row.
    """
    test_case = db.query(TestCase).filter_by(name=name, family=family).first()
    if test_case is not None:
        return test_case

    # Lock the legacy row so concurrent writers for different families cannot
    # claim it twice. Under READ COMMITTED a waiter re-checks the WHERE clause
    # after the lock is released and sees that the row no longer matches.
    legacy = db.query(TestCase).filter_by(name=name, family=None).with_for_update().first()
    if legacy is not None:
        try:
            with db.begin_nested():
                legacy.family = family
                db.flush()
        except DBAPIError as error:
            if postgres_error_details(error)[0] != "23505":
                raise
            # Another writer created (name, family) while this row was being
            # claimed. Use the row that won.
            return db.query(TestCase).filter_by(name=name, family=family).one()
        return legacy

    return get_or_create(
        db,
        TestCase,
        filter_kwargs={"name": name, "family": family},
        creation_kwargs={"category": category, "template_id": template_id},
    )


def get_artefact_identity(fields: dict[str, Any]) -> dict[str, Any]:
    """Return lookup fields without metadata outside the existing unique keys."""
    family = fields["family"]
    identity = {"name": fields["name"], "version": fields["version"], "family": family}
    # TODO(raul): remove later in TO-416
    match family:
        case "snap" | "charm":
            identity |= {"track": fields["track"], "branch": fields["branch"]}
        case "deb":
            identity |= {"series": fields["series"], "repo": fields["repo"], "source": fields["source"]}
        case "image":
            identity = {"family": family, "sha256": fields["sha256"]}
    return identity


# TODO(raul): remove later in TO-416 (flat-field writes are removed in TO-427)
ARTEFACT_FLAT_FIELDS = (
    "store",
    "branch",
    "track",
    "series",
    "repo",
    "source",
    "os",
    "release",
    "sha256",
    "owner",
    "image_url",
)


def merge_flat_fields_into_attributes(attributes: dict[str, Any] | None, fields: dict[str, Any]) -> dict[str, Any]:
    """Return a new attributes dict with the non-empty flat fields overriding existing keys."""
    flat_values = {field: str(value) for field in ARTEFACT_FLAT_FIELDS if (value := fields.get(field))}
    return {**(attributes or {}), **flat_values}


def sync_flat_fields_to_attributes(artefact: Artefact) -> None:
    artefact.attributes = merge_flat_fields_into_attributes(
        artefact.attributes,
        {field: getattr(artefact, field) for field in ARTEFACT_FLAT_FIELDS},
    )


def get_or_create_environments(
    session: Session,
    environment_keys: Iterable[tuple[str, str]],
) -> list[Environment]:
    """Get existing environments and bulk-create any missing ones."""
    unique_keys = list(dict.fromkeys(environment_keys))
    if not unique_keys:
        return []

    existing = session.scalars(
        select(Environment).where(tuple_(Environment.name, Environment.architecture).in_(unique_keys))
    ).all()
    existing_map = {(env.name, env.architecture): env for env in existing}
    missing_keys = [k for k in unique_keys if k not in existing_map]

    if missing_keys:
        insert_stmt = (
            pg_insert(Environment)
            .values([{"name": name, "architecture": arch} for name, arch in missing_keys])
            .on_conflict_do_nothing()
            .returning(Environment)
        )
        for env in session.scalars(insert_stmt).all():
            existing_map[(env.name, env.architecture)] = env

        if len(existing_map) < len(unique_keys):
            still_missing = [k for k in unique_keys if k not in existing_map]
            for env in session.scalars(
                select(Environment).where(tuple_(Environment.name, Environment.architecture).in_(still_missing))
            ).all():
                existing_map[(env.name, env.architecture)] = env

    return [existing_map[k] for k in unique_keys]


def create_test_execution_relevant_link(
    session: Session, test_execution_id: int, label: str, url: HttpUrl
) -> TestExecutionRelevantLink:
    new_link = TestExecutionRelevantLink(test_execution_id=test_execution_id, label=label, url=url)
    session.add(new_link)
    session.commit()
    session.refresh(new_link)
    return new_link
