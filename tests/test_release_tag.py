"""Tests for the release workflow's tag rules (``scripts/release_tag.py``)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from release_tag import ReleaseInfo, main, parse_tag, read_package_version


def test_whole_repo_tag_matching_the_package_version() -> None:
    info = parse_tag("v0.1.0", "0.1.0")
    assert info == ReleaseInfo(tag="v0.1.0", experiment=None, version="0.1.0", prerelease=False)
    assert info.title == "quantum-reality-checks v0.1.0"


def test_whole_repo_tag_with_a_suffix_is_a_prerelease() -> None:
    info = parse_tag("v0.1.0-dryrun.1", "0.1.0")
    assert info.prerelease
    assert info.version == "0.1.0"
    assert info.title == "quantum-reality-checks v0.1.0-dryrun.1"


def test_whole_repo_tag_must_match_the_package_version() -> None:
    with pytest.raises(ValueError, match=r"version 0\.2\.0 but pyproject\.toml says 0\.1\.0"):
        parse_tag("v0.2.0", "0.1.0")


@pytest.mark.parametrize(
    ("tag", "experiment", "title"),
    [
        ("data-warehouse-v0.1.0", "data-warehouse", "Data warehouse experiment v0.1.0"),
        ("kpi-sampling-v2.0.1", "kpi-sampling", "KPI sampling experiment v2.0.1"),
        ("uk-quantum-safe-v0.0.1", "uk-quantum-safe", "UK quantum-safe experiment v0.0.1"),
        ("query-optimiser-v1.2.3", "query-optimiser", "Query optimiser experiment v1.2.3"),
    ],
)
def test_experiment_tags_are_versioned_independently(tag: str, experiment: str, title: str) -> None:
    info = parse_tag(tag, "0.1.0")
    assert info.experiment == experiment
    assert not info.prerelease
    assert info.title == title


def test_experiment_prerelease() -> None:
    assert parse_tag("kpi-sampling-v0.1.0-rc.2", "0.1.0").prerelease


@pytest.mark.parametrize(
    "tag", ["0.1.0", "v0.1", "v0.1.0.0", "release-1", "v0.1.0-", "v0.1.0-bad/suffix", "V0.1.0"]
)
def test_malformed_tags_are_rejected(tag: str) -> None:
    with pytest.raises(ValueError, match=r"is not v<x\.y\.z>"):
        parse_tag(tag, "0.1.0")


def test_unknown_experiment_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown experiment 'data-lake'"):
        parse_tag("data-lake-v0.1.0", "0.1.0")


def test_reads_this_repository_version() -> None:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    assert read_package_version(pyproject).count(".") == 2


def test_read_version_fails_without_a_version_line(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[project]\nname = 'x'\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no version line"):
        read_package_version(path)


def test_main_writes_github_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    assert main(["release_tag.py", "data-warehouse-v0.3.0-rc.1"]) == 0
    written = output.read_text(encoding="utf-8").splitlines()
    assert written == [
        "title=Data warehouse experiment v0.3.0-rc.1",
        "experiment=data-warehouse",
        "version=0.3.0",
        "prerelease=true",
    ]
    assert "prerelease=true" in capsys.readouterr().out


def test_main_rejects_a_bad_tag(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["release_tag.py", "nonsense"]) == 1
    assert "error:" in capsys.readouterr().err


def test_main_needs_exactly_one_argument(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["release_tag.py"]) == 2
    assert "usage" in capsys.readouterr().err
