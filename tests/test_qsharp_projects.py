"""Unit tests for finding Q# projects, their ``@Test()`` callables, and reading QDK reports."""

from __future__ import annotations

from pathlib import Path

import pytest

from reality_checks.shared.qsharp_projects import (
    QSharpProject,
    QSharpTestReport,
    declared_tests,
    declared_tests_in_source,
    find_projects,
    parse_report,
    report_problems,
    short_name,
    strip_comments,
)


def make_project(parent: Path, name: str, files: dict[str, str]) -> Path:
    root = parent / name
    (root / "src").mkdir(parents=True)
    (root / "qsharp.json").write_text("{}", encoding="utf-8")
    for relative, text in files.items():
        path = root / "src" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class TestFindProjects:
    def test_finds_only_folders_with_a_manifest_sorted_by_name(self, tmp_path: Path) -> None:
        make_project(tmp_path, "zeta", {})
        make_project(tmp_path, "alpha", {})
        (tmp_path / "no-manifest" / "src").mkdir(parents=True)
        (tmp_path / "stray-file.txt").write_text("x", encoding="utf-8")

        projects = find_projects(tmp_path)

        assert [p.name for p in projects] == ["alpha", "zeta"]
        assert projects[0].root == tmp_path / "alpha"

    def test_empty_folder_has_no_projects(self, tmp_path: Path) -> None:
        assert find_projects(tmp_path) == []

    def test_missing_folder_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="Q# folder not found"):
            find_projects(tmp_path / "nope")


class TestDeclaredTests:
    def test_finds_operations_and_functions(self) -> None:
        source = """
            @Test()
            operation First() : Unit {}
            @Test()
            function Second() : Unit {}
            operation NotATest() : Unit {}
        """
        assert declared_tests_in_source(source) == ["First", "Second"]

    def test_allows_spacing_visibility_and_other_attributes(self) -> None:
        source = "@Test( )\n  @Config(Unrestricted)\n  internal operation Spaced() : Unit {}"
        assert declared_tests_in_source(source) == ["Spaced"]

    def test_ignores_commented_out_tests(self) -> None:
        source = """
            // @Test()
            // operation LineComment() : Unit {}
            /* @Test()
               operation BlockComment() : Unit {} */
            @Test() operation Real() : Unit {}
        """
        assert declared_tests_in_source(source) == ["Real"]

    def test_entry_points_are_not_tests(self) -> None:
        assert declared_tests_in_source("@EntryPoint()\noperation Main() : Unit {}") == []

    def test_strip_comments_keeps_code(self) -> None:
        assert (
            strip_comments("let x = 1; // note\n/* a\nb */let y = 2;") == "let x = 1; \nlet y = 2;"
        )

    def test_collects_tests_from_every_file_including_subfolders(self, tmp_path: Path) -> None:
        root = make_project(
            tmp_path,
            "demo",
            {
                "A.qs": "@Test() operation B1() : Unit {}",
                "nested/C.qs": "@Test() function A1() : Unit {}",
                "notes.txt": "@Test() operation NotQSharp() : Unit {}",
            },
        )
        project = QSharpProject(name="demo", root=root)
        assert [p.name for p in project.source_files] == ["A.qs", "C.qs"]
        assert declared_tests(project) == ["A1", "B1"]

    def test_project_without_tests_declares_none(self, tmp_path: Path) -> None:
        root = make_project(tmp_path, "empty", {"Op.qs": "operation Op() : Unit {}"})
        assert declared_tests(QSharpProject(name="empty", root=root)) == []


# Reports in the format qdk 1.34.0's run_tests(verbose=2) prints (taken from its source code).
PASSING_REPORT = """Running 2 tests...
Running RealityChecks.Shared.Tests.First...
PASSED: RealityChecks.Shared.Tests.First
Running RealityChecks.Shared.Tests.Second...
PASSED: RealityChecks.Shared.Tests.Second

Finished tests: 2 passed, 0 failed.
"""

FAILING_REPORT = """Running 2 tests...
Running Demo.First...
PASSED: Demo.First
Running Demo.Second...

FAILED: Demo.Second
Error: n = 1: qubit 0 is not in |+>.

Finished tests: 1 passed, 1 failed.
 FAILED: Demo.Second
"""


class TestParseReport:
    def test_passing_report(self) -> None:
        report = parse_report(PASSING_REPORT)
        assert report == QSharpTestReport(count=2, passed=["First", "Second"], failed=[])

    def test_failure_is_listed_once_with_the_error(self) -> None:
        report = parse_report(FAILING_REPORT, error="1 test(s) failed")
        assert report.count == 2
        assert report.passed == ["First"]
        assert report.failed == ["Second"]
        assert report.error == "1 test(s) failed"

    def test_zero_tests(self) -> None:
        report = parse_report("Running 0 tests...\n\nFinished tests: 0 passed, 0 failed.\n")
        assert report == QSharpTestReport(count=0, passed=[], failed=[])

    def test_missing_header(self) -> None:
        assert parse_report("").count is None

    def test_short_name(self) -> None:
        assert short_name("A.B.C") == "C"
        assert short_name("C") == "C"


class TestReportProblems:
    def test_all_good(self) -> None:
        report = parse_report(PASSING_REPORT)
        assert report_problems(report, ["First", "Second"]) == []

    def test_zero_tests_found_is_a_problem(self) -> None:
        report = parse_report("Running 0 tests...\n")
        problems = report_problems(report, [])
        assert "the QDK found zero Q# tests" in problems
        assert "the source declares no @Test() callables" in problems

    def test_qdk_missing_a_declared_test_is_a_problem(self) -> None:
        report = parse_report(PASSING_REPORT)
        problems = report_problems(report, ["First", "Second", "Third"])
        assert "the QDK ran 2 tests but the source declares 3" in problems
        assert any(p.startswith("passed ['First', 'Second'] but declared") for p in problems)

    def test_failures_are_reported(self) -> None:
        report = parse_report(FAILING_REPORT, error="1 test(s) failed")
        assert report_problems(report, ["First", "Second"]) == ["failed: Second"]

    def test_unexplained_error_is_reported(self) -> None:
        report = parse_report(PASSING_REPORT, error="boom")
        assert report_problems(report, ["First", "Second"]) == ["run_tests raised an error: boom"]

    def test_missing_header_is_reported(self) -> None:
        assert report_problems(parse_report(""), ["First"])[0].startswith("the QDK report has no")
