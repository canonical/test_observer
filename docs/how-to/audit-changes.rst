===============================================================
How to Verify Audit Logs for Artefacts and Environment Reviews
===============================================================

Test Observer records an audit log, or changelog, for each artefact and each
environment review of an artefact. Every time one of these records is created,
updated or deleted, Test Observer stores a full snapshot of the record together
with when the change happened and who made it. Use these logs to trace how an
artefact reached its current status or how an environment review decision was
made, for example during a retrospective audit or an investigation.

You can browse the changelogs in the Test Observer dashboard or query them with
the REST API.

Before you begin
================

Sign in to Test Observer, or use an API key for an application. The changelogs
are only visible to users and applications with the required permissions:

* ``view_artefact`` to view an artefact's changelog.
* ``view_environment_review`` to view an environment review's changelog.

For how users and applications get permissions, see :doc:`Understanding Test
Observer Authentication <../explanation/authentication-and-authorization>`.
For instructions on using the Swagger UI or making requests with ``curl``, see
:doc:`Access the Test Observer API <access-rest-api>`, and for API keys, see
:doc:`How to Authenticate with Test Observer <authenticate>`.

View an artefact's changelog
============================

1. Open the artefact's page in the dashboard.
2. In the page header, next to the artefact's status and reviewers, select
   **Changelog**.

The **Artefact changelog** page lists one entry per change, newest first. Each
entry shows:

* **Date**: when the change was made, in your browser's local time.
* **Operation**: **Created**, **Updated** or **Deleted**.
* **Author**: who made the change, followed by the kind of author in
  parentheses, for example ``Jane Doe (user)``.

Entries are shown 50 per page; use **Previous** and **Next** to move between
pages.

If an artefact has been approved or rejected, the page header also shows who
made that decision after the status, for example "by Jane Doe". This is the
author of the change that moved the artefact into its current status. If that
change was not recorded, the header shows "Author unavailable".

View an environment review's changelog
======================================

1. Open the artefact's page in the dashboard.
2. Expand the environment whose review you want to check.
3. Select **View review changelog**.

The **Environment review changelog** page has the same layout as the artefact
changelog. Changes to an environment review include changes to its review
decisions and review comment.

If you are not signed in, the changelog pages ask you to log in. If your
account does not have the required permission, they show a message saying you
don't have permission to view the changelog.

Inspect a single change
=======================

Each changelog entry has two actions:

* **Detail** opens the **Changelog detail** page. It shows the entry's
  operation, date and author, and a table with every field of the record's
  snapshot and its value.
* **JSON** opens the raw audit entry, as returned by the API, in a new browser
  tab. If nothing opens, allow pop-ups for the Test Observer dashboard and try
  again.

The **Changelog detail** page also has a **JSON** button.

Query the audit log with the API
================================

The audit endpoints are under ``/v1/audit``. They are read-only.

.. list-table:: Audit endpoints
   :header-rows: 1

   * - Goal
     - Request
     - Required permission
   * - List an artefact's changes
     - ``GET /v1/audit/artefacts/{artefact_id}``
     - ``view_artefact``
   * - Get one artefact change with its snapshot
     - ``GET /v1/audit/artefacts/{artefact_id}/{audit_id}``
     - ``view_artefact``
   * - List an environment review's changes
     - ``GET /v1/audit/environment-reviews/{review_id}``
     - ``view_environment_review``
   * - Get one environment review change with its snapshot
     - ``GET /v1/audit/environment-reviews/{review_id}/{audit_id}``
     - ``view_environment_review``

Find the IDs
------------

* **Artefact ID**: the number at the end of the artefact page's URL in the
  dashboard, or the ``id`` field returned by artefact endpoints such as
  ``GET /v1/artefacts``.
* **Review ID**: send ``GET /v1/artefacts/{artefact_id}/environment-reviews``
  (requires ``view_environment_review``). Each item in the response has an
  ``id`` and the ``environment`` it belongs to. In the dashboard, the review ID
  also appears in the URL of the environment review changelog page.
* **Audit ID**: the ``id`` of an entry in a list response, or the last number
  in the URL of a **Changelog detail** page.

List changes
------------

The list endpoints return the newest changes first. Use the ``limit`` (default
50, maximum 1000 unless configured otherwise) and ``offset`` (default 0) query
parameters to page through the results. For example, using an API key:

.. code-block:: bash

   API_URL="https://test-observer-api.canonical.com"
   curl -H "Authorization: Bearer ${API_KEY}" \
     "${API_URL}/v1/audit/artefacts/123?limit=20&offset=0"

The response looks like this:

.. code-block:: json

   {
     "entries": [
       {
         "id": 4567,
         "created_at": "2026-11-20T14:03:12.345678Z",
         "operation": "U",
         "author": {
           "user_id": 42,
           "application_id": null,
           "automation_name": null,
           "kind": "user",
           "name": "Jane Doe"
         }
       }
     ],
     "count": 7,
     "limit": 20,
     "offset": 0,
     "decision_author": {"kind": "user", "name": "Jane Doe"}
   }

``count`` is the total number of entries for the record. ``decision_author``
is only returned for artefacts. It identifies who moved the artefact into its
current approved (``APPROVED``) or rejected (``MARKED_AS_FAILED``) status. Its
``kind`` and ``name`` are ``null`` when the artefact has no decision yet or the
decision was not recorded in the audit log.

If the artefact or review has no recorded changes, or does not exist,
``entries`` is empty and ``count`` is ``0``.

Get a single change
-------------------

The detail endpoints return the same ``id``, ``created_at``, ``operation`` and
``author`` fields as a list entry, plus ``data``: the full snapshot of the
record's columns. For example:

.. code-block:: bash

   curl -H "Authorization: Bearer ${API_KEY}" \
     "${API_URL}/v1/audit/environment-reviews/89/4570"

A ``404 Not Found`` response means there is no audit entry with that ID for
the given artefact or review.

Interpret the entries
=====================

Operations
----------

.. list-table::
   :header-rows: 1

   * - API value
     - Dashboard label
     - Meaning
     - Snapshot contents
   * - ``I``
     - Created
     - The record was inserted.
     - The new record.
   * - ``U``
     - Updated
     - The record was modified.
     - The record after the change.
   * - ``D``
     - Deleted
     - The record was deleted.
     - The record as it was when deleted.

Each snapshot contains the whole record, not just the fields that changed. To
find out what a change did, compare its snapshot with the snapshot of the
previous entry for the same record. For example, compare the ``status`` field
of consecutive artefact snapshots to see when it changed, or the
``review_decision`` and ``review_comment`` fields of consecutive environment
review snapshots.

Changes made in the same database transaction share the same timestamp. Entry
IDs increase in the order the changes were written.

Authors
-------

The ``author.kind`` field, shown in parentheses in the dashboard, is one of:

``user``
   A person signed in to Test Observer. ``user_id`` identifies the user and
   ``name`` is their name.

``application``
   A client using an application API key. ``application_id`` identifies the
   application and ``name`` is the application name.

``automation``
   A background task or administration script, identified by
   ``automation_name``, for example ``celery.integrate_with_kernel_swm`` or
   ``scripts.delete_artefact``.

If no author was recorded for a change, ``kind`` and ``name`` are ``null``
and the dashboard shows the author as "Unknown".

Limitations
-----------

* Only artefacts and environment reviews are audited. Changes to other
  records, such as test executions, test results or reviewer assignments, are
  not included.
* Changes made before audit logging was enabled on your Test Observer instance
  are not recorded. The first entry for an older record may therefore be an
  update rather than a creation, and ``decision_author`` may be empty for
  artefacts decided before then.
