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

"""Convert JUnit XML (e.g. pytest ``--junitxml``) into Test Observer results and metadata."""

from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from test_observer.data_access.models_enums import TestResultStatus

from .models import TestResultRequest

MAX_IO_LOG_CHARS = 256 * 1024
MAX_COMMENT_CHARS = 64 * 1024
MAX_METADATA_LENGTH = 200
MAX_WARNINGS = 50


class JUnitParseError(ValueError):
    pass


@dataclass
class ParsedJUnit:
    test_results: list[TestResultRequest] = field(default_factory=list)
    execution_metadata: dict[str, list[str]] = field(default_factory=dict)
    truncated: int = 0
    warnings: list[str] = field(default_factory=list)

    def warn(self, message: str) -> None:
        if len(self.warnings) < MAX_WARNINGS:
            self.warnings.append(message)
        elif len(self.warnings) == MAX_WARNINGS:
            self.warnings.append("Further warnings omitted")


def parse_junit(content: bytes) -> ParsedJUnit:
    """Parse a JUnit XML document with a ``testsuites`` or ``testsuite`` root.

    Only testsuite properties become execution metadata; testcase properties are ignored.
    """
    try:
        root = fromstring(content, forbid_dtd=True)
    except ParseError as e:
        raise JUnitParseError(f"Invalid XML: {e}") from e
    except DefusedXmlException as e:
        raise JUnitParseError(f"Unsupported XML: {e}") from e

    parsed = ParsedJUnit()
    match _local_name(root):
        case "testsuites":
            for suite in _children(root, "testsuite"):
                _parse_testsuite(suite, parsed)
        case "testsuite":
            _parse_testsuite(root, parsed)
        case other:
            raise JUnitParseError(f"Unexpected root element <{other}>, expected <testsuites> or <testsuite>")

    # A dict keeps the first-seen position of a name but the last occurrence's result.
    unique: dict[str, TestResultRequest] = {}
    for result in parsed.test_results:
        if result.name in unique:
            parsed.warn(f"Duplicate test case {result.name!r}; the last occurrence wins")
        unique[result.name] = result
    parsed.test_results = list(unique.values())
    return parsed


def _local_name(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _children(element: Element, name: str) -> list[Element]:
    return [child for child in element if _local_name(child) == name]


def _parse_testsuite(root_suite: Element, parsed: ParsedJUnit) -> None:
    # Iterative so deeply nested suites cannot hit the recursion limit
    stack = [(root_suite.get("name", ""), iter(root_suite))]
    while stack:
        category, children = stack[-1]
        # Visit children in document order so that, with duplicate names, the last one in the file wins
        child = next(children, None)
        if child is None:
            stack.pop()
            continue
        match _local_name(child):
            case "properties":
                for prop in _children(child, "property"):
                    _add_metadata(prop, parsed)
            case "testcase":
                _parse_testcase(child, category, parsed)
            case "testsuite":
                stack.append((child.get("name", ""), iter(child)))


def _add_metadata(prop: Element, parsed: ParsedJUnit) -> None:
    name = prop.get("name", "")
    value = prop.get("value")
    if value is None:
        value = prop.text or ""

    if not name.strip() or not value.strip():
        parsed.warn(f"Ignored testsuite property {name!r} with an empty name or value")
    elif len(name) > MAX_METADATA_LENGTH or len(value) > MAX_METADATA_LENGTH:
        parsed.warn(f"Ignored testsuite property {name[:50]!r}: name and value are limited to {MAX_METADATA_LENGTH}")
    else:
        values = parsed.execution_metadata.setdefault(name, [])
        if value not in values:
            values.append(value)


def _parse_testcase(testcase: Element, category: str, parsed: ParsedJUnit) -> None:
    name = testcase.get("name", "")
    if not name:
        parsed.warn("Ignored a testcase without a name")
        return

    problems = _children(testcase, "error") + _children(testcase, "failure")
    skips = _children(testcase, "skipped")
    if problems:
        status = TestResultStatus.FAILED
    elif skips:
        status = TestResultStatus.SKIPPED
    else:
        status = TestResultStatus.PASSED

    comment = ", ".join(e.get("message", "") for e in [*problems, *skips])
    # Each element is stripped, like the yq conversion in charm-integration-testing does
    io_log = "\n".join((e.text or "").strip() for e in _children(testcase, "system-out"))

    parsed.test_results.append(
        TestResultRequest(
            name=name,
            status=status,
            template_id=testcase.get("classname", ""),
            category=category,
            comment=_truncate(comment, MAX_COMMENT_CHARS, "comment", name, parsed),
            io_log=_truncate(io_log, MAX_IO_LOG_CHARS, "io_log", name, parsed),
        )
    )


def _truncate(text: str, limit: int, label: str, test_name: str, parsed: ParsedJUnit) -> str:
    """Keep the end of oversized text, where failures usually show, behind a marker line."""
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    parsed.truncated += 1
    parsed.warn(f"Truncated {label} of {test_name!r} to its last {limit} characters")
    return f"[truncated {omitted} characters]\n{text[-limit:]}"
