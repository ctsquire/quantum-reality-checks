"""Test-session guards shared by every test in the repository.

**No skipped tests.** A skipped or expected-to-fail ("xfail") test looks harmless in a CI log but
means something was not checked. This guard turns any skip or xfail, including a whole test file
skipped at import time (for example because ``qdk`` is not installed), into a failed test run.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

import pytest

GUARD_TITLE = "skipped or xfailed tests are not allowed"


class NoSkipsGuard:
    """Records every skipped or xfailed test and fails the session if there are any."""

    def __init__(self) -> None:
        self.offenders: list[str] = []

    def _record(self, report: pytest.CollectReport | pytest.TestReport) -> None:
        if report.skipped or hasattr(report, "wasxfail"):
            self.offenders.append(report.nodeid or "<collection>")

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        self._record(report)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self._record(report)

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        if self.offenders:
            terminalreporter.section(GUARD_TITLE, sep="=", red=True, bold=True)
            for nodeid in self.offenders:
                terminalreporter.line(f"not allowed: {nodeid}")

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        # A file skipped at import time leaves "no tests collected" (exit code 5); report both
        # that and a clean pass as a failure. Real failures and errors keep their own code.
        quiet = (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED)
        if self.offenders and session.exitstatus in quiet:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_configure(config: pytest.Config) -> None:
    config.pluginmanager.register(NoSkipsGuard(), "no-skips-guard")


def pytest_report_header() -> str:
    """Print the QDK version at the top of every test run, so each CI log records it."""
    try:
        return f"qdk: {version('qdk')}"
    except PackageNotFoundError:
        return "qdk: not installed"
