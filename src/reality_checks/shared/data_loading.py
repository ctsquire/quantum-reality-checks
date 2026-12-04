"""Read a classical table on the Q# simulator and count the work of one lookup."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from qdk import Context


def _word_width(table: Sequence[int]) -> int:
    if not table:
        raise ValueError("A lookup needs at least one row.")
    if any(type(value) is not int or not 0 <= value < 2**63 for value in table):
        raise ValueError("Table values must be unsigned integers that fit in 63 bits.")
    return max(1, max(table).bit_length())


def read_row(context: Context, table: Sequence[int], row: int) -> int:
    """Read one row on the simulator. Load quantum/shared into the supplied QDK context."""
    width = _word_width(table)
    if not 0 <= row < len(table):
        raise IndexError("Row outside table.")
    return int(context.code.RealityChecks.Shared.ReadTableRow(list(table), row, width))


@dataclass(frozen=True)
class LookupCounts:
    """Logical resources for one forward read before choosing a hardware model."""

    logical_qubits: int
    t_gates: int
    ccz_gates: int
    measurements: int

    @property
    def t_equivalent(self) -> int:
        """Count four T gates per temporary AND, reported as a CCZ by this estimator."""
        return self.t_gates + 4 * self.ccz_gates


def estimate_lookup(
    context: Context, table: Sequence[int], mode: Literal["costed", "free"] = "costed"
) -> LookupCounts:
    """Count a real lookup or charge one assumed measurement step for an ideal memory read."""
    width = _word_width(table)
    if mode not in ("costed", "free"):
        raise ValueError("Choose costed or free loading.")
    counts = context.logical_counts(
        context.code.RealityChecks.Shared.EstimateTableLoad, list(table), width, mode == "free"
    )
    return LookupCounts(
        counts["numQubits"], counts["tCount"], counts["cczCount"], counts["measurementCount"]
    )
