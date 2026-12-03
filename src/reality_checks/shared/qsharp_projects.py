"""Find the Q# projects in the repository and the tests each one declares.

A *Q# project* is a folder containing a ``qsharp.json`` manifest and a ``src/`` folder of
``.qs`` files. A *Q# test* is a callable marked with the ``@Test()`` attribute: it takes no
input, and the simulator reports it as failed if it raises an error (for example a ``Fact``
check that is false).

Reading the declared test names straight from the source gives the test runner an independent
count to check against, so a project whose tests are silently not found makes CI fail.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

MANIFEST = "qsharp.json"

# Matches `@Test()` followed by an optional visibility keyword, then `operation` or `function`
# and the callable's name. Other attributes (e.g. `@Config(...)`) may sit in between.
_TEST_CALLABLE = re.compile(
    r"@Test\(\s*\)\s*(?:@\w+\([^)]*\)\s*)*(?:internal\s+)?(?:operation|function)\s+(\w+)"
)
_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


@dataclass(frozen=True)
class QSharpProject:
    """One Q# project: its short name (the folder name) and the folder holding ``qsharp.json``."""

    name: str
    root: Path

    @property
    def source_files(self) -> list[Path]:
        """Every ``.qs`` file under the project's ``src/`` folder, in a stable order."""
        return sorted((self.root / "src").rglob("*.qs"))


def find_projects(quantum_dir: Path) -> list[QSharpProject]:
    """Return every Q# project directly inside ``quantum_dir``, sorted by name.

    Raises ``FileNotFoundError`` if ``quantum_dir`` does not exist, so a mistyped path fails
    loudly instead of looking like "no projects".
    """
    if not quantum_dir.is_dir():
        raise FileNotFoundError(f"Q# folder not found: {quantum_dir}")
    return [
        QSharpProject(name=child.name, root=child)
        for child in sorted(quantum_dir.iterdir())
        if child.is_dir() and (child / MANIFEST).is_file()
    ]


def strip_comments(source: str) -> str:
    """Remove ``//`` and ``/* */`` comments so commented-out tests are not counted."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", source))


def declared_tests_in_source(source: str) -> list[str]:
    """Return the names of the ``@Test()`` callables declared in one Q# source text."""
    return _TEST_CALLABLE.findall(strip_comments(source))


def declared_tests(project: QSharpProject) -> list[str]:
    """Return the sorted names of every ``@Test()`` callable in a project's source files."""
    names: list[str] = []
    for path in project.source_files:
        names.extend(declared_tests_in_source(path.read_text(encoding="utf-8")))
    return sorted(names)


# --- Reading the QDK's test report ------------------------------------------------------------
#
# ``qdk.test_utils.run_tests(verbose=2)`` prints a report and returns nothing. It raises
# ``RuntimeError`` if a test fails, but it does *not* complain when it finds zero tests. So the
# report is parsed here and checked against the tests declared in the source.

_RUNNING = re.compile(r"^Running (\d+) tests\.\.\.$", re.MULTILINE)
_PASSED = re.compile(r"^PASSED: (\S+)$", re.MULTILINE)
_FAILED = re.compile(r"^\s*FAILED: (\S+)$", re.MULTILINE)


def short_name(qualified: str) -> str:
    """``RealityChecks.Shared.Tests.Foo`` → ``Foo``."""
    return qualified.rsplit(".", 1)[-1]


@dataclass(frozen=True)
class QSharpTestReport:
    """What one ``run_tests`` call reported for one project."""

    count: int | None  # from "Running N tests..."; None if that line is missing
    passed: list[str]  # short names, in the order they ran
    failed: list[str]  # short names, each once
    error: str | None = None  # the RuntimeError message, if run_tests raised one


def parse_report(text: str, error: str | None = None) -> QSharpTestReport:
    """Turn the text printed by ``run_tests(verbose=2)`` into a ``QSharpTestReport``."""
    running = _RUNNING.search(text)
    failed: list[str] = []
    for name in _FAILED.findall(text):
        if short_name(name) not in failed:
            failed.append(short_name(name))
    return QSharpTestReport(
        count=int(running.group(1)) if running else None,
        passed=[short_name(name) for name in _PASSED.findall(text)],
        failed=failed,
        error=error,
    )


def report_problems(report: QSharpTestReport, declared: list[str]) -> list[str]:
    """List everything wrong with a project's test run; an empty list means all is well.

    ``declared`` is the list of ``@Test()`` names read from the source (see ``declared_tests``).
    """
    problems: list[str] = []
    if not declared:
        problems.append("the source declares no @Test() callables")
    if report.count is None:
        problems.append("the QDK report has no 'Running N tests...' line")
    elif report.count == 0:
        problems.append("the QDK found zero Q# tests")
    elif report.count != len(declared):
        problems.append(f"the QDK ran {report.count} tests but the source declares {len(declared)}")
    if report.failed:
        problems.append(f"failed: {', '.join(report.failed)}")
    if report.error is not None and not report.failed:
        problems.append(f"run_tests raised an error: {report.error}")
    if sorted(report.passed) != sorted(declared) and not report.failed:
        problems.append(f"passed {sorted(report.passed)} but declared {sorted(declared)}")
    return problems
