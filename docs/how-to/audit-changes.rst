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

Use the dashboard
=================

Open an artefact's page in the dashboard to find links to its changelog and to
the changelog of each of its environment reviews. From a changelog you can:

* See every change to the artefact or environment review, newest first, with
  when it happened, the operation and who made it.
* Open a single change to see the full snapshot of the record after that
  change, or its raw JSON.

Operations are shown as **Created** (``I`` in the API), **Updated** (``U``) or
**Deleted** (``D``). An author can be a signed-in user, an application using an
API key, or an automation such as a background task.

For approved or rejected artefacts, the artefact page also shows who made the
decision.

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
