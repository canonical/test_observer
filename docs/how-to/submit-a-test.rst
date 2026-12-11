Submit a test to Test Observer
==============================

Below are the main steps involved in submitting a test to Test Observer (TO):

#. Inform TO that testing has started
#. Submit the results of the testing
#. Inform TO that testing has ended

Note that if you want to execute multiple test plans on the same environment, or test on multiple environments then you will need to repeat the steps for each test execution.

Inform TO that testing has started
----------------------------------

Send a ``PUT`` request to the `start_test endpoint <https://test-observer-api.canonical.com/docs#/test-executions/start_test_execution_v1_test_executions_start_test_put>`_ with a body following the schema appropriate to the type of artefact you are testing (the aforementioned link includes the different schemas). The body of this request includes information about the artefact, the environment and the test plan. TO will store this information and return a test execution id that you will need to submit the results to. It is worth noting that a test execution is not a single test. It is a collection of tests grouped together under a single test plan to be executed on a single environment.

Submit the results of the testing
---------------------------------

When you have the results of your testing, you can submit them to TO using a ``POST`` to the `test-results <https://test-observer-api.canonical.com/docs#/test-executions/post_results_v1_test_executions__id__test_results_post>`_ endpoint. This endpoint may be called multiple times in case you wanted to submit the results in batches.

Submit the results as JUnit XML
-------------------------------

If your tests produce JUnit XML (for example ``pytest --junitxml=junit.xml``), you can upload the file instead of converting it to JSON. Send it as the body of a ``POST`` to ``/v1/test-executions/{id}/junit``. It needs the same permission as the ``test-results`` endpoint::

    curl -X POST "$TEST_OBSERVER_API/v1/test-executions/$ID/junit" \
        -H "Authorization: Bearer $TOKEN" \
        -H "Content-Type: application/xml" \
        --data-binary @junit.xml

The file may have a ``<testsuites>`` or a ``<testsuite>`` root, and may contain several test suites. TO does not store the file. The results are merged per test case: a test case that already has a result in the execution is updated in place, and results for other test cases are kept. Uploading the same file again changes nothing and keeps issue attachments. If a result changes, its issue attachments are cleared and the attachment rules are evaluated again. The response summarises what was recorded and lists any warnings.

Each ``<testcase>`` with a ``name`` becomes a test result (one without a name is skipped with a warning, and if a name repeats, the last occurrence is kept):

.. list-table::
    :header-rows: 1

    * - JUnit
      - Test Observer
    * - ``testcase`` ``name``
      - Test case name
    * - ``testcase`` ``classname``
      - Template ID
    * - ``testsuite`` ``name``
      - Category
    * - ``<failure>`` or ``<error>``; ``<skipped>``; neither
      - ``FAILED``; ``SKIPPED``; ``PASSED``
    * - ``message`` attributes of those elements, joined with commas
      - Comment, keeping at most the last 65536 characters
    * - ``<system-out>`` elements, each stripped of leading and trailing whitespace, joined with newlines
      - IO log, keeping at most the last 262144 characters

Text over a limit is truncated, with a ``[truncated N characters]`` line first, and reported in the warnings. The upload itself must be at most 32 MiB; a larger body is rejected with HTTP 413 and nothing is recorded. XML that is malformed, has a root other than ``<testsuites>`` or ``<testsuite>``, or contains a document type declaration is rejected with HTTP 422 and nothing is recorded.

Each ``<property>`` of a ``<testsuite>`` is added to the execution metadata as is: the property ``name`` is the metadata category and its ``value`` (or, without a ``value`` attribute, its text) is one metadata value. A property holds a single value, so repeat the property to give a category several values. Repeated identical values are stored once; the order of values within a category is not guaranteed. For example::

    <properties>
        <property name="charm" value="postgresql-k8s"/>
        <property name="charm" value="mysql-k8s"/>
        <property name="charm:postgresql-k8s:revision" value="[495]"/>
    </properties>

adds ``charm`` with the values ``postgresql-k8s`` and ``mysql-k8s``, and ``charm:postgresql-k8s:revision`` with the single value ``[495]``. Values are not decoded, so a JSON list is stored as one value. Names and values must be 1 to 200 characters and not blank; others are skipped with a warning. Properties of a ``<testcase>`` are ignored.

Metadata is only ever added: an upload never removes metadata already on the execution, whether it came from an earlier upload or from another endpoint.

A file without test cases is valid. It submits no results but still records the ``<testsuite>`` properties.

Inform TO that testing has ended
--------------------------------

Once testing has been completed and you have submitted the results to TO, you should inform TO that the test execution has ended. You can do so by sending a ``PATCH`` request to the `test-executions <https://test-observer-api.canonical.com/docs#/test-executions/patch_test_execution_v1_test_executions__id__patch>`_ endpoint with a body containing::

    {
        "status": "COMPLETED"
    }

TO will then parse the submitted results and set the status of the test execution to either ``PASSED`` (if all tests passed), ``FAILED`` (if some tests failed), or ``ENDED_PREMATURELY`` (if no tests were submitted).
