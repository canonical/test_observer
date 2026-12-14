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

from pathlib import Path

import pytest

from test_observer.controllers.test_executions.junit import (
    MAX_COMMENT_CHARS,
    MAX_IO_LOG_CHARS,
    MAX_WARNINGS,
    JUnitParseError,
    parse_junit,
)
from test_observer.data_access.models_enums import TestResultStatus

SAMPLES = Path(__file__).parent / "junit_samples"

EXPECTED_METADATA = {
    "charm_qa:charm": ["postgresql-k8s"],
    "charm_qa:warning": ['slow, "quoted" & <odd>', "second warning"],
    "charm_qa:juju": ['["3.6.1"]'],
}


@pytest.mark.parametrize("sample", ["pytest_xunit1.xml", "pytest_xunit2.xml", "bare_testsuite.xml"])
def test_pytest_output(sample: str):
    parsed = parse_junit((SAMPLES / sample).read_bytes())

    assert parsed.execution_metadata == EXPECTED_METADATA
    assert parsed.warnings == []
    results = {r.name: r for r in parsed.test_results}
    assert {name: r.status for name, r in results.items()} == {
        "test_ok": TestResultStatus.PASSED,
        "test_fail": TestResultStatus.FAILED,
        "test_skip": TestResultStatus.SKIPPED,
        "test_xfail": TestResultStatus.SKIPPED,
        "test_error_teardown": TestResultStatus.FAILED,
        "test_unicode_ü": TestResultStatus.PASSED,
    }
    failed = results["test_fail"]
    assert failed.category == "pytest"
    assert failed.template_id == "samples.test_sample.TestDb"
    assert failed.comment == "AssertionError: one is not two\nassert 1 == 2"
    assert "about to fail" in failed.io_log
    assert results["test_skip"].comment == "not today"
    assert results["test_error_teardown"].comment == 'failed on teardown with "RuntimeError: teardown boom"'
    assert "ünïcode ✓" in results["test_unicode_ü"].io_log


def test_zero_test_cases_still_records_metadata():
    parsed = parse_junit((SAMPLES / "planning.xml").read_bytes())

    assert parsed.test_results == []
    assert parsed.execution_metadata == {
        "charm_qa:planning:failure:reason": ["no candidate bundle"],
        "charm_qa:charm": ["postgresql-k8s"],
    }


def test_multiple_suites_and_nested_suites():
    parsed = parse_junit(b"""
        <testsuites>
          <testsuite name="a"><properties><property name="k" value="v"/></properties>
            <testcase name="t1" classname="c1"/>
            <testsuite name="inner"><testcase name="t2"/></testsuite>
          </testsuite>
          <testsuite name="b"><properties><property name="k" value="v"/><property name="k" value="w"/></properties>
            <testcase name="t3"><failure/></testcase>
          </testsuite>
        </testsuites>""")

    assert [(r.name, r.category, r.template_id, r.status) for r in parsed.test_results] == [
        ("t1", "a", "c1", TestResultStatus.PASSED),
        ("t2", "inner", "", TestResultStatus.PASSED),
        ("t3", "b", "", TestResultStatus.FAILED),
    ]
    assert parsed.execution_metadata == {"k": ["v", "w"]}


def test_duplicate_across_nested_suites_keeps_the_last_in_document_order():
    parsed = parse_junit(
        b"""<testsuite>
          <testsuite name="inner"><testcase name="t"/></testsuite>
          <testcase name="t"><failure/></testcase>
        </testsuite>"""
    )

    assert [(r.name, r.category, r.status) for r in parsed.test_results] == [("t", "", TestResultStatus.FAILED)]


def test_deeply_nested_suites_do_not_hit_the_recursion_limit():
    depth = 5000
    document = b"<testsuite>" * depth + b'<testcase name="deep"/>' + b"</testsuite>" * depth

    assert [r.name for r in parse_junit(document).test_results] == ["deep"]


def test_testcase_properties_are_ignored():
    parsed = parse_junit(
        b'<testsuite><testcase name="t"><properties><property name="k" value="v"/></properties></testcase></testsuite>'
    )

    assert parsed.execution_metadata == {}


def test_comment_and_io_log_follow_the_charm_actions():
    parsed = parse_junit(b"""
        <testsuite name="s"><testcase name="t">
          <skipped message="s1"/><failure message="f1"/><error message="e1"/>
          <system-out>\n  one\n</system-out><system-out>two\n\n</system-out><system-err>ignored</system-err>
        </testcase></testsuite>""")

    [result] = parsed.test_results
    assert result.status == TestResultStatus.FAILED
    assert result.comment == "e1, f1, s1"
    assert result.io_log == "one\ntwo"


def test_property_value_can_be_element_text():
    parsed = parse_junit(b'<testsuite><properties><property name="k">text</property></properties></testsuite>')

    assert parsed.execution_metadata == {"k": ["text"]}


def test_invalid_properties_and_testcases_are_skipped_with_warnings():
    long = "x" * 201
    parsed = parse_junit(
        f"""<testsuite>
          <properties>
            <property name="" value="v"/><property name="k" value=" "/>
            <property name="{long}" value="v"/><property name="k2" value="{long}"/>
          </properties>
          <testcase classname="c"/>
          <testcase name="dup"/><testcase name="dup"><failure/></testcase>
        </testsuite>""".encode()
    )

    assert parsed.execution_metadata == {}
    assert [(r.name, r.status) for r in parsed.test_results] == [
        ("dup", TestResultStatus.FAILED),
    ]
    assert len(parsed.warnings) == 6  # includes the duplicate


def test_oversized_text_is_truncated_keeping_the_end():
    big = "a" * 10 + "b" * MAX_IO_LOG_CHARS
    comment = "c" * 5 + "d" * MAX_COMMENT_CHARS
    case = f'<testcase name="t"><failure message="{comment}"/><system-out>{big}</system-out></testcase>'
    parsed = parse_junit(f"<testsuite>{case}</testsuite>".encode())

    [result] = parsed.test_results
    assert result.io_log == "[truncated 10 characters]\n" + "b" * MAX_IO_LOG_CHARS
    assert result.comment == "[truncated 5 characters]\n" + "d" * MAX_COMMENT_CHARS
    assert parsed.truncated == 2
    assert len(parsed.warnings) == 2


def test_warnings_are_capped():
    testcases = "<testcase/>" * (MAX_WARNINGS + 10)
    parsed = parse_junit(f"<testsuite>{testcases}</testsuite>".encode())

    assert len(parsed.warnings) == MAX_WARNINGS + 1
    assert parsed.warnings[-1] == "Further warnings omitted"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not xml",
        b"<testsuite>",
        b"<html/>",
        b'<!DOCTYPE d [<!ENTITY e "x">]><testsuite name="&e;"/>',
        b'<!DOCTYPE d [<!ENTITY e SYSTEM "file:///etc/passwd">]><testsuite name="&e;"/>',
    ],
)
def test_invalid_or_unsafe_xml_is_rejected(content: bytes):
    with pytest.raises(JUnitParseError):
        parse_junit(content)
