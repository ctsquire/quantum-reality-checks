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
