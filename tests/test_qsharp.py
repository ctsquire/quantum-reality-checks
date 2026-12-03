"""Run every Q# ``@Test()`` callable in every Q# project on the QDK simulator.

For each folder in ``quantum/`` that has a ``qsharp.json``, this loads the project and runs its
tests with ``qdk.test_utils.run_tests``. A project fails if any Q# test fails, if no Q# tests are
found, or if the tests the QDK ran differ from the ``@Test()`` callables declared in the source.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

import pytest

from reality_checks.shared.qsharp_projects import QSharpProject, declared_tests, find_projects

# Without the QDK this whole file is skipped, which the no-skips guard turns into a failure.
test_utils: Any = pytest.importorskip("qdk.test_utils")

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS = find_projects(REPO_ROOT / "quantum")


def short_name(name: str) -> str:
    """``RealityChecks.Shared.Tests.Foo`` → ``Foo``."""
    return name.rsplit(".", 1)[-1]


class QSharpTestResult(Protocol):
    """The parts of a QDK test result this file relies on."""

    name: str
    passed: bool


_RESULTS: dict[str, list[QSharpTestResult]] = {}


def run_project_tests(project: QSharpProject) -> list[QSharpTestResult]:
    """Run (once per session) every Q# test in a project and return the QDK's results."""
    if project.name not in _RESULTS:
        _RESULTS[project.name] = list(test_utils.run_tests(str(project.root)))
    return _RESULTS[project.name]


def result_name(result: QSharpTestResult) -> str:
    return short_name(str(result.name))


def result_passed(result: QSharpTestResult) -> bool:
    return bool(result.passed)


def test_there_is_at_least_one_qsharp_project() -> None:
    assert PROJECTS, "no Q# projects (folders with qsharp.json) found under quantum/"


@pytest.mark.parametrize("project", PROJECTS, ids=lambda p: p.name)
def test_qsharp_project_has_tests_and_all_pass(project: QSharpProject) -> None:
    declared = declared_tests(project)
    assert declared, f"Q# project {project.name!r} declares no @Test() callables"

    results = run_project_tests(project)
    assert results, f"qdk.test_utils.run_tests found zero Q# tests in {project.name!r}"
    assert sorted(result_name(r) for r in results) == declared

    failed = [result_name(r) for r in results if not result_passed(r)]
    assert not failed, f"Q# tests failed in {project.name!r}: {failed}"


@pytest.mark.parametrize(
    ("project", "test_name"),
    [(project, name) for project in PROJECTS for name in declared_tests(project)],
    ids=lambda value: value.name if isinstance(value, QSharpProject) else str(value),
)
def test_qsharp_test(project: QSharpProject, test_name: str) -> None:
    """One pytest entry per Q# test, so the CI log names each Q# test that ran."""
    matching = [r for r in run_project_tests(project) if result_name(r) == test_name]
    assert len(matching) == 1, f"{test_name} was not run exactly once: {matching}"
    assert result_passed(matching[0]), f"Q# test {test_name} failed: {matching[0]}"
