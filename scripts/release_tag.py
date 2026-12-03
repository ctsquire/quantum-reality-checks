"""Work out what a pushed git tag releases, for the release workflow.

Two kinds of tag are accepted:

* ``v<version>`` releases the whole repository. The version must match ``pyproject.toml``.
* ``<experiment>-v<version>`` (for example ``data-warehouse-v0.1.0``) marks a release of one
  experiment's results. Experiments are versioned on their own, so no match is required.

A version may carry a suffix after a hyphen (``v0.1.0-rc.1``); such releases are marked as
pre-releases on GitHub. Anything else is rejected, so a mistyped tag fails the workflow.

Run as ``python scripts/release_tag.py <tag>``: prints the details and, inside GitHub Actions,
writes them to ``$GITHUB_OUTPUT`` for later steps.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

EXPERIMENTS = {
    "data-warehouse": "Data warehouse experiment",
    "kpi-sampling": "KPI sampling experiment",
    "uk-quantum-safe": "UK quantum-safe experiment",
    "query-optimiser": "Query optimiser experiment",
}
REPO_NAME = "quantum-reality-checks"

_TAG = re.compile(
    r"^(?:(?P<experiment>[a-z0-9-]+)-)?v(?P<version>\d+\.\d+\.\d+)(?:-(?P<suffix>[0-9A-Za-z.]+))?$"
)
_PYPROJECT_VERSION = re.compile(r'^version = "([^"]+)"$', re.MULTILINE)


@dataclass(frozen=True)
class ReleaseInfo:
    """What a tag releases."""

    tag: str
    experiment: str | None  # None means the whole repository
    version: str  # without any pre-release suffix
    prerelease: bool

    @property
    def title(self) -> str:
        label = EXPERIMENTS[self.experiment] if self.experiment else REPO_NAME
        return f"{label} {self.tag.removeprefix(f'{self.experiment}-' if self.experiment else '')}"


def parse_tag(tag: str, package_version: str) -> ReleaseInfo:
    """Check a tag against the rules above and describe the release; raise ``ValueError`` if not."""
    match = _TAG.match(tag)
    if match is None:
        raise ValueError(f"tag {tag!r} is not v<x.y.z>[-suffix] or <experiment>-v<x.y.z>[-suffix]")
    experiment = match.group("experiment")
    version = match.group("version")
    if experiment is not None and experiment not in EXPERIMENTS:
        known = ", ".join(sorted(EXPERIMENTS))
        raise ValueError(f"unknown experiment {experiment!r} in tag {tag!r}; known: {known}")
    if experiment is None and version != package_version:
        raise ValueError(
            f"tag {tag!r} is version {version} but pyproject.toml says {package_version}"
        )
    return ReleaseInfo(
        tag=tag,
        experiment=experiment,
        version=version,
        prerelease=match.group("suffix") is not None,
    )


def read_package_version(pyproject: Path) -> str:
    match = _PYPROJECT_VERSION.search(pyproject.read_text(encoding="utf-8"))
    if match is None:
        raise ValueError(f"no version line in {pyproject}")
    return match.group(1)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: release_tag.py <tag>", file=sys.stderr)
        return 2
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        info = parse_tag(argv[1], read_package_version(pyproject))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    outputs = {
        "title": info.title,
        "experiment": info.experiment or "",
        "version": info.version,
        "prerelease": str(info.prerelease).lower(),
    }
    for key, value in outputs.items():
        print(f"{key}={value}")
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.writelines(f"{key}={value}\n" for key, value in outputs.items())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
