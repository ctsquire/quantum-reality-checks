"""Run every Q# ``@Test()`` callable in every Q# project on the QDK's simulator.

For each folder in ``quantum/`` with a ``qsharp.json``, this loads the project and runs its tests
with ``qdk.test_utils.run_tests``. A project fails if any Q# test fails, if no Q# tests are found,
or if the tests the QDK ran differ from the ``@Test()`` callables declared in the source.
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path
from typing import Any

import pytest

from reality_checks.shared.qsharp_projects import (
    QSharpProject,
    QSharpTestReport,
    declared_tests,
    find_projects,
    parse_report,
    report_problems,
)

# Without the QDK this whole file is skipped, which the no-skips guard turns into a failure.
qsharp: Any = pytest.importorskip("qdk.qsharp")
test_utils: Any = pytest.importorskip("qdk.test_utils")

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS = find_projects(REPO_ROOT / "quantum")

_TEXT: dict[str, str] = {}
_REPORTS: dict[str, QSharpTestReport] = {}


def run_project_tests(project: QSharpProject) -> QSharpTestReport:
    """Load a Q# project and run all its tests (once per session), keeping the QDK's report."""
    if project.name not in _REPORTS:
        qsharp.init(project_root=str(project.root))
        buffer = io.StringIO()
        error: str | None = None
        with contextlib.redirect_stdout(buffer):
            try:
                test_utils.run_tests(verbose=2)
            except RuntimeError as exc:  # run_tests raises if any test fails
                error = str(exc)
        _TEXT[project.name] = buffer.getvalue()
        _REPORTS[project.name] = parse_report(buffer.getvalue(), error)
    return _REPORTS[project.name]


def test_there_is_at_least_one_qsharp_project() -> None:
    assert PROJECTS, "no Q# projects (folders with qsharp.json) found under quantum/"


@pytest.mark.parametrize("project", PROJECTS, ids=lambda p: p.name)
def test_qsharp_project_has_tests_and_all_pass(project: QSharpProject) -> None:
    report = run_project_tests(project)
    # Shown in the CI log by `pytest -rA`: the QDK's own record of which Q# tests ran.
    print(f"--- QDK test report for quantum/{project.name} ---\n{_TEXT[project.name]}")
    problems = report_problems(report, declared_tests(project))
    assert not problems, f"Q# project {project.name!r}: " + "; ".join(problems)


@pytest.mark.parametrize(
    ("project", "test_name"),
    [(project, name) for project in PROJECTS for name in declared_tests(project)],
    ids=lambda value: value.name if isinstance(value, QSharpProject) else str(value),
)
def test_qsharp_test(project: QSharpProject, test_name: str) -> None:
    """One pytest entry per Q# test, so the CI log names each Q# test and its outcome."""
    report = run_project_tests(project)
    assert test_name not in report.failed, f"Q# test {test_name} failed:\n{report.error}"
    assert report.passed.count(test_name) == 1, f"Q# test {test_name} did not run exactly once"
