How-to guides
==============

These guides accompany you through the key operations in Test Observer's workflow, providing practical instructions for common tasks.


Authentication
--------------

Before you can submit test results or use the Test Observer dashboard, you need to authenticate. Test Observer supports both interactive login via Ubuntu One SSO for human users, and API key authentication for automated systems and CI/CD pipelines.

.. toctree::
    :maxdepth: 1

    access-rest-api
    authenticate
    manage-api-keys

Submitting test results
-----------------------

The core workflow in Test Observer involves starting a test execution, submitting results, and marking the execution as complete. This process works the same way regardless of whether you're testing snaps, debs, charms, or images.

.. toctree::
    :maxdepth: 1

    submit-a-test

Managing test results
---------------------

Once test results are in Test Observer, you can view, triage, and compare them using the dashboard and API.

.. toctree::
    :maxdepth: 1

    triage-test-results

Auditing
--------

Test Observer keeps a changelog of every change to artefacts and their environment reviews, so you can check who changed what and when.

.. toctree::
    :maxdepth: 1

    audit-changes
