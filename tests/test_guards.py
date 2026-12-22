"""Prove the no-skips guard in ``conftest.py`` works, by running small pytest sessions with it."""

from __future__ import annotations

from pathlib import Path

import pytest

CONFTEST = Path(__file__).with_name("conftest.py")


@pytest.fixture(params=["one at a time", "side by side"])
def guarded(request: pytest.FixtureRequest, pytester: pytest.Pytester) -> pytest.Pytester:
    """A scratch pytest project that uses this repository's conftest, run both ways."""
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    if request.param == "side by side":
        pytester.makeini("[pytest]\naddopts = -n 2\n")
    return pytester


def test_passing_tests_are_allowed(guarded: pytest.Pytester) -> None:
    guarded.makepyfile("def test_ok():\n    assert True\n")
    result = guarded.runpytest()
    result.assert_outcomes(passed=1)
    assert result.ret == pytest.ExitCode.OK
    assert "not allowed" not in result.stdout.str()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            "import pytest\n\ndef test_skip():\n    pytest.skip('not today')\n", id="skip-call"
        ),
        pytest.param(
            "import pytest\n\n@pytest.mark.skip\ndef test_skip():\n    pass\n", id="skip-marker"
        ),
        pytest.param(
            "import pytest\n\n@pytest.mark.skipif(True, reason='x')\ndef test_skip():\n    pass\n",
            id="skipif-marker",
        ),
    ],
)
def test_a_skipped_test_fails_the_session(guarded: pytest.Pytester, body: str) -> None:
    guarded.makepyfile(body)
    result = guarded.runpytest()
    result.assert_outcomes(skipped=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*skipped or xfailed tests are not allowed*", "not allowed: *"])


def test_a_whole_module_skipped_at_import_fails_the_session(guarded: pytest.Pytester) -> None:
    guarded.makepyfile(
        "import pytest\n"
        "pytest.importorskip('a_module_that_does_not_exist')\n"
        "def test_never_runs():\n    pass\n"
    )
    result = guarded.runpytest()
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*skipped or xfailed tests are not allowed*"])


def test_a_skipped_module_beside_a_passing_one_fails_the_session(
    guarded: pytest.Pytester,
) -> None:
    guarded.makepyfile(
        test_missing="import pytest\npytest.importorskip('a_module_that_does_not_exist')\n",
        test_fine="def test_ok():\n    assert True\n",
    )
    result = guarded.runpytest()
    result.assert_outcomes(passed=1, skipped=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["not allowed: test_missing.py"])


def test_an_xfailed_test_fails_the_session(guarded: pytest.Pytester) -> None:
    guarded.makepyfile(
        "import pytest\n\n@pytest.mark.xfail\ndef test_broken():\n    assert False\n"
    )
    result = guarded.runpytest()
    result.assert_outcomes(xfailed=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_a_real_failure_keeps_its_own_exit_code(guarded: pytest.Pytester) -> None:
    guarded.makepyfile(
        "import pytest\n\n"
        "def test_fails():\n    assert False\n\n"
        "def test_skip():\n    pytest.skip('x')\n"
    )
    result = guarded.runpytest()
    result.assert_outcomes(failed=1, skipped=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
