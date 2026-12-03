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

View an artefact's changelog
============================

1. Open the artefact's page in the dashboard.
2. In the page header, next to the artefact's status and reviewers, select
   **Changelog**.

The **Artefact changelog** page lists one entry per change, newest first. Each
entry shows:

* **Date**: when the change was made, in your browser's local time.
* **Operation**: **Created** (``I`` in the API), **Updated** (``U``) or
  **Deleted** (``D``). Created and updated entries hold the record as it was
  after the change; deleted entries hold the record as it was when deleted.
* **Author**: who made the change, followed by the kind of author in
  parentheses. The author can be a signed-in user (``Jane Doe (user)``), an
  application using an API key (``my-ci (application)``) or an automation such
  as a background task (``celery.integrate_with_kernel_swm (automation)``). If
  no author was recorded, it is shown as **Unknown**.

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
changelog, including the **Created** (``I``), **Updated** (``U``) and
**Deleted** (``D``) operations. Changes to an environment review include changes to its review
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

The audit endpoints are under ``/v1/audit``. They are read-only. For how to
authenticate and send requests, see :doc:`Access the Test Observer API
<access-rest-api>`.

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
