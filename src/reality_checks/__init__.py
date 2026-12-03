"""Quantum reality checks: does a quantum computer beat an ordinary one for real data jobs?

Each sub-package holds the Python side of one experiment. The quantum code itself is written
in Q# and lives in ``quantum/<name>/`` at the top of the repository.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("quantum-reality-checks")
except PackageNotFoundError:  # pragma: no cover - only when running from an uninstalled checkout
    __version__ = "0.0.0"

__all__ = ["__version__"]
