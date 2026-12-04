"""Checks on the package layout itself."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

import reality_checks

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "module",
    [
        "reality_checks.shared",
        "reality_checks.data_warehouse",
        "reality_checks.kpi_sampling",
        "reality_checks.uk_quantum_safe",
        "reality_checks.query_optimiser",
    ],
)
def test_experiment_packages_import(module: str) -> None:
    assert importlib.import_module(module).__doc__


def test_version_matches_pyproject() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"$', pyproject, re.MULTILINE)
    assert match is not None
    assert reality_checks.__version__ == match.group(1)


def test_package_is_marked_as_typed() -> None:
    assert (Path(reality_checks.__file__).parent / "py.typed").is_file()
