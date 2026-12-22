"""Turn the work of a quantum program into time and hardware, for tiny and enormous tables.

The path from Q# to "how long would it take?" has three steps:

1. The QDK counts the *logical* work of one repeated step at several table sizes that run
   directly (``LogicalCost``).
2. ``fit_costs`` finds how each count grows with the table, so the step can be sized for tables
   far too large to compile (``CostModel``).
3. The counts for the whole run (one step × number of repeats) go through the QDK's *physical*
   estimator for each hardware profile (``estimate`` and ``sweep``).

The repeats are applied before step 3, so a longer run correctly needs stronger error correction.
Multiplying the runtime of a single step would hide that.

The estimator is ``qdk.estimator``, the original QDK estimator. The QDK marks it as deprecated in
favour of ``qdk.qre``, but the newer module has no Floquet code and does not offer the six
published hardware profiles used here. The version is pinned and written to every result.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from functools import cache
from importlib.metadata import version
from itertools import pairwise
from typing import Any

import numpy as np
import numpy.typing as npt
from qdk.estimator import LogicalCounts

QDK_VERSION = version("qdk")
ESTIMATOR_API = "qdk.estimator.LogicalCounts.estimate"

# The estimator holds the runtime in a 64-bit count of nanoseconds, which silently wraps round
# after about 584 years. Longer runs are split into batches of at most this many operations.
BATCH_OPERATIONS = 10**9

# The estimator stops looking at code distance 50 by default. The largest runs on the least
# reliable qubits need slightly more, so the search limit is raised. It changes no other result.
MAX_CODE_DISTANCE = 99


@dataclass(frozen=True)
class HardwareProfile:
    """A type of qubit and the error-correction scheme that protects it."""

    name: str
    label: str  # plain-English chart label
    qubit: str  # the QDK's name for the qubit type
    code: str  # the QDK's name for the error-correction scheme
    #: Estimator parameters that replace the published ones, as (name, value). See ``improved``.
    changes: tuple[tuple[str, Any], ...] = ()


def _profile(qubit: str, code: str, label: str) -> HardwareProfile:
    return HardwareProfile(f"{qubit}/{code}", label, qubit, code)


#: Every valid pairing of the QDK's six qubit types with its two built-in schemes. The Floquet
#: code needs the two-qubit measurements that only the Majorana types offer.
PROFILES: tuple[HardwareProfile, ...] = (
    _profile("qubit_gate_us_e3", "surface_code", "Slow gates, 1 error in 1,000"),
    _profile("qubit_gate_us_e4", "surface_code", "Slow gates, 1 error in 10,000"),
    _profile("qubit_gate_ns_e3", "surface_code", "Fast gates, 1 error in 1,000"),
    _profile("qubit_gate_ns_e4", "surface_code", "Fast gates, 1 error in 10,000"),
    _profile("qubit_maj_ns_e4", "surface_code", "Majorana, 1 error in 10,000, surface code"),
    _profile("qubit_maj_ns_e4", "floquet_code", "Majorana, 1 error in 10,000, Floquet code"),
    _profile("qubit_maj_ns_e6", "surface_code", "Majorana, 1 error in 1,000,000, surface code"),
    _profile("qubit_maj_ns_e6", "floquet_code", "Majorana, 1 error in 1,000,000, Floquet code"),
)


@dataclass(frozen=True)
class LogicalCost:
    """Error-free work: qubits held at once, and operations performed one after another."""

    qubits: int
    t_gates: int = 0
    rotations: int = 0
    rotation_depth: int = 0
    ccz_gates: int = 0
    ccix_gates: int = 0
    measurements: int = 0

    @classmethod
    def from_counts(cls, counts: Mapping[str, int]) -> LogicalCost:
        """Read the dictionary returned by ``Context.logical_counts``."""
        return cls(*(int(counts.get(name, 0)) for name in _QDK_NAMES))

    @property
    def operations(self) -> int:
        """All counted operations, used to decide how to split a long run."""
        return self.t_gates + self.rotations + self.ccz_gates + self.ccix_gates + self.measurements

    def repeated(self, times: int) -> LogicalCost:
        """Do the same work ``times`` times in a row, reusing the qubits."""
        if times < 1:
            raise ValueError("Repeat the work at least once.")
        return LogicalCost(self.qubits, *(count * times for count in self._operation_counts()))

    def then(self, other: LogicalCost) -> LogicalCost:
        """This work, then some more on the same qubits."""
        pairs = zip(self._operation_counts(), other._operation_counts(), strict=True)
        return LogicalCost(max(self.qubits, other.qubits), *(a + b for a, b in pairs))

    def split(self, batches: int) -> LogicalCost:
        """One of ``batches`` equal parts, rounding each count up."""
        return LogicalCost(
            self.qubits, *(-(-count // batches) for count in self._operation_counts())
        )

    def _operation_counts(self) -> tuple[int, ...]:
        return tuple(getattr(self, field.name) for field in fields(self))[1:]

    def to_counts(self) -> dict[str, int]:
        """The dictionary the QDK's physical estimator expects."""
        return dict(zip(_QDK_NAMES, (self.qubits, *self._operation_counts()), strict=True))


# In the same order as the fields of LogicalCost.
_QDK_NAMES = (
    "numQubits",
    "tCount",
    "rotationCount",
    "rotationDepth",
    "cczCount",
    "ccixCount",
    "measurementCount",
)


@dataclass(frozen=True)
class Estimate:
    """One row of a sweep: a problem size on one hardware profile."""

    rows: int
    profile: str
    qubit_type: str
    error_correction: str
    error_budget: float
    logical_qubits: int  # used by the program, before room for moving data around
    t_count: int  # T states consumed, including four for each CCZ
    code_distance: int  # strength of the error correction
    physical_qubits: int
    runtime_seconds: float
    qdk_version: str
    estimator_api: str


def estimate(
    rows: int, cost: LogicalCost, profile: HardwareProfile, error_budget: float = 0.001
) -> Estimate:
    """Size one complete run. ``error_budget`` is the accepted chance that the whole run fails.

    A long run is treated as equal batches in a row that share the error budget equally. Failure
    chances add up, so this gives the same guarantee as estimating the run in one piece.
    """
    if not 0 < error_budget < 1:
        raise ValueError("The error budget must be between 0 and 1.")
    batches = max(1, -(-cost.operations // BATCH_OPERATIONS))
    result = LogicalCounts(cost.split(batches).to_counts()).estimate(
        {
            "qubitParams": {"name": profile.qubit, **dict(profile.changes)},
            "qecScheme": {"name": profile.code, "maxCodeDistance": MAX_CODE_DISTANCE},
            "errorBudget": error_budget / batches,
        }
    )
    physical, breakdown = result["physicalCounts"], result["physicalCounts"]["breakdown"]
    nanoseconds = float(physical["runtime"])
    expected = float(breakdown["logicalDepth"]) * float(result["logicalQubit"]["logicalCycleTime"])
    if not math.isclose(nanoseconds, expected, rel_tol=1e-6):
        raise OverflowError(
            f"The estimator returned {nanoseconds} ns but its depth × cycle time is {expected} ns."
        )
    # The number of physical qubits is a 64-bit count too, and wraps round in the same way.
    needed = float(breakdown["algorithmicLogicalQubits"]) * float(
        result["logicalQubit"]["physicalQubits"]
    )
    if float(physical["physicalQubits"]) < 0.999 * needed:
        raise OverflowError(f"The program needs {needed:.3g} physical qubits, too many to count.")
    return Estimate(
        rows=rows,
        profile=profile.name,
        qubit_type=profile.qubit,
        error_correction=profile.code,
        error_budget=error_budget,
        logical_qubits=cost.qubits,
        # Counted from the whole run, because each batch rounds its share up.
        t_count=cost.t_gates
        + 4 * (cost.ccz_gates + cost.ccix_gates)
        + cost.rotations * int(breakdown["numTsPerRotation"] or 0),
        code_distance=int(result["logicalQubit"]["codeDistance"]),
        physical_qubits=int(physical["physicalQubits"]),
        runtime_seconds=nanoseconds * batches / 1e9,
        qdk_version=QDK_VERSION,
        estimator_api=ESTIMATOR_API,
    )


def sweep(
    costs: Mapping[int, LogicalCost],
    profiles: Iterable[HardwareProfile] = PROFILES,
    error_budget: float = 0.001,
) -> list[Estimate]:
    """Size every (table size, whole-run cost) pair on every hardware profile."""
    chosen = tuple(profiles)
    return [
        estimate(rows, cost, profile, error_budget)
        for rows, cost in costs.items()
        for profile in chosen
    ]


# --- Better hardware ----------------------------------------------------------------------------


@cache
def published_parameters(profile: HardwareProfile) -> dict[str, Any]:
    """The operation times and error rates the QDK uses for this qubit type."""
    result = LogicalCounts(LogicalCost(1, t_gates=1).to_counts()).estimate(
        {"qubitParams": {"name": profile.qubit}, "qecScheme": {"name": profile.code}}
    )
    return dict(result["jobParams"]["qubitParams"])


def improved(
    profile: HardwareProfile, *, faster: int = 1, more_reliable: float = 1
) -> HardwareProfile:
    """The same qubits with every operation time and every error rate divided by a factor.

    The estimator keeps times as whole nanoseconds and silently rounds anything finer, so a factor
    that does not divide them exactly is refused.
    """
    if faster < 1 or more_reliable < 1:
        raise ValueError("The factors must be at least 1.")
    changes: list[tuple[str, Any]] = []
    for name, value in published_parameters(profile).items():
        if name.endswith("Time"):
            nanoseconds, unit = value.split()
            if unit != "ns" or int(nanoseconds) % faster:
                raise ValueError(f"{value} divided by {faster} is not a whole number of ns.")
            changes.append((name, f"{int(nanoseconds) // faster} ns"))
        elif isinstance(value, dict):  # measurements have two error rates
            changes.append((name, {part: rate / more_reliable for part, rate in value.items()}))
        elif name.endswith("ErrorRate"):
            changes.append((name, value / more_reliable))
    return replace(profile, changes=tuple(changes))


# --- Growing a cost beyond the sizes that compile ---------------------------------------------


def _growth_terms(rows: int) -> list[float]:
    """The shapes a table circuit's cost is built from, for a table of 2^b rows.

    A constant; the b address qubits; the 2^⌊b/2⌋ + 2^⌈b/2⌉ blocks the QDK uses to clear a
    lookup cheaply; and one unit of work per row.
    """
    bits = rows.bit_length() - 1
    if rows != 2**bits:
        raise ValueError("Cost models cover table sizes that are powers of two.")
    return [1, bits, 2 ** (bits // 2) + 2 ** (bits - bits // 2), rows]


def _swap_growth_terms(rows: int, swap_bits: int) -> list[float]:
    """The shapes a select-swap read's cost is built from, for blocks of 2^k rows out of 2^b.

    As above, plus the number of blocks, which are visited one at a time, and the size of a block,
    whose rows are held and swapped side by side.
    """
    constant, bits, clearing, _ = _growth_terms(rows)
    if not 0 <= swap_bits <= bits:
        raise ValueError("A block cannot be larger than the table.")
    return [constant, bits, clearing, rows // 2**swap_bits, 2**swap_bits]


def _block_growth_terms(rows: int, block_bits: int) -> list[float]:
    """The shapes a block search step's cost is built from, for blocks of 2^k rows out of 2^b.

    The circuit only ever looks up a block, so it costs the same as reading a table with one row for
    each block, plus work for every row of the block.
    """
    if not 0 <= block_bits < rows.bit_length() - 1:
        raise ValueError("A block search needs at least two blocks.")
    return [*_growth_terms(rows // 2**block_bits), 2**block_bits]


@dataclass(frozen=True)
class CostModel:
    """How each logical count of one repeated step grows with the number of rows."""

    #: One set of growth coefficients per LogicalCost field.
    coefficients: tuple[tuple[float, ...], ...]

    def predict(self, rows: int) -> LogicalCost:
        """The step's cost at ``rows``, rounded to whole operations."""
        return _evaluate(self.coefficients, _growth_terms(rows))


@dataclass(frozen=True)
class SwapCostModel:
    """The same for a step that uses the select-swap read, which also has a block size to choose."""

    coefficients: tuple[tuple[float, ...], ...]

    def predict(self, rows: int, swap_bits: int) -> LogicalCost:
        """The step's cost at ``rows`` with blocks of 2^``swap_bits`` rows.

        Clearing the read borrows the qubits that held the block. This model is for blocks big
        enough to supply them, which the cheapest block sizes for wide values are.
        """
        return _evaluate(self.coefficients, _swap_growth_terms(rows, swap_bits))


@dataclass(frozen=True)
class BlockCostModel:
    """The same for a step that loads a block of rows and runs the filter on all of them."""

    coefficients: tuple[tuple[float, ...], ...]
    value_bits: int

    def predict(self, rows: int, block_bits: int) -> LogicalCost:
        """The step's cost at ``rows`` with blocks of 2^``block_bits`` rows.

        The filter and the clearing of the read each need workspace beside the block, one after the
        other. The fit is made where the filter needs more, so the clearing is checked here.
        """
        terms = _block_growth_terms(rows, block_bits)
        cost = _evaluate(self.coefficients, terms)
        while_clearing = self.value_bits * 2**block_bits + round(terms[2]) - 1
        return replace(cost, qubits=max(cost.qubits, while_clearing))


def _evaluate(coefficients: Iterable[Sequence[float]], terms: Sequence[float]) -> LogicalCost:
    # Python 3.12 made sum() more exact for floats. fsum() gives the same answer on every version.
    counts = [
        round(math.fsum(c * t for c, t in zip(row, terms, strict=True))) for row in coefficients
    ]
    if min(counts) < 0:
        raise ValueError(f"The fitted costs are negative: {counts}.")
    return LogicalCost(*counts)


def _solve(
    terms: npt.NDArray[np.float64], costs: Iterable[LogicalCost]
) -> tuple[tuple[float, ...], ...]:
    counts = np.array([tuple(cost.to_counts().values()) for cost in costs], dtype=float)
    scale = np.abs(terms).max(axis=0)
    solution = np.linalg.lstsq(terms / scale, counts, rcond=None)[0] / scale[:, None]
    # These circuits do a whole number of operations per row, block or address qubit. Remove the
    # rounding noise around those whole numbers, or a trillion rows would magnify it.
    whole = np.round(solution)
    solution = np.where(np.abs(solution - whole) < 1e-6, whole, solution)
    worst = np.abs(terms @ solution - counts).max()
    if worst > 0.5:
        raise ValueError(f"The costs do not follow the expected growth (off by {worst:.2f}).")
    return tuple(tuple(float(v) for v in row) for row in solution.T)


def fit_costs(costs: Mapping[int, LogicalCost]) -> CostModel:
    """Fit the growth of every count to directly measured sizes (at least five).

    The fit must match every measured count to within half an operation, or this raises
    ``ValueError``. A looser fit could be close at small sizes and badly wrong at a trillion rows.
    Two parts of a circuit can also compete for the most qubits, with the winner changing just past
    the sizes measured. Check a prediction against a larger direct count whenever one is possible.
    """
    if len(costs) < 5:
        raise ValueError("Fit the four growth terms to at least five table sizes.")
    terms = np.array([_growth_terms(rows) for rows in costs], dtype=float)
    return CostModel(_solve(terms, costs.values()))


def fit_swap_costs(costs: Mapping[tuple[int, int], LogicalCost]) -> SwapCostModel:
    """The same fit for the select-swap read, from counts at (rows, swap bits)."""
    if len({rows for rows, _ in costs}) < 4 or len(costs) < 6:
        raise ValueError("Fit the five growth terms to at least six counts at four table sizes.")
    terms = np.array([_swap_growth_terms(*size) for size in costs], dtype=float)
    return SwapCostModel(_solve(terms, costs.values()))


def fit_block_costs(
    costs: Mapping[tuple[int, int], LogicalCost], value_bits: int
) -> BlockCostModel:
    """The same fit for a block search, from counts at (rows, block bits)."""
    if len({rows for rows, _ in costs}) < 4 or len(costs) < 6:
        raise ValueError("Fit the five growth terms to at least six counts at four table sizes.")
    terms = np.array([_block_growth_terms(*size) for size in costs], dtype=float)
    return BlockCostModel(_solve(terms, costs.values()), value_bits)


# --- Comparing with a classical time ------------------------------------------------------------


def break_even(
    rows: Sequence[int], quantum_seconds: Sequence[float], classical_seconds: Sequence[float]
) -> float | None:
    """The table size from which quantum stays at least as fast, or ``None`` if it never does.

    Between the listed sizes both times are read off straight lines on a log-log chart. If quantum
    is ahead at every size, this returns the smallest size listed: the true point may be lower.
    """
    if not len(rows) == len(quantum_seconds) == len(classical_seconds) > 0:
        raise ValueError("Give one quantum and one classical time per table size.")
    if any(a >= b for a, b in pairwise(rows)):
        raise ValueError("List the table sizes in increasing order.")
    gaps = [math.log(q / c) for q, c in zip(quantum_seconds, classical_seconds, strict=True)]
    if gaps[-1] > 0:
        return None
    last_behind = max((index for index, gap in enumerate(gaps) if gap > 0), default=None)
    if last_behind is None:
        return float(rows[0])
    before, after = gaps[last_behind], gaps[last_behind + 1]
    low, high = math.log(rows[last_behind]), math.log(rows[last_behind + 1])
    return math.exp(low + (high - low) * before / (before - after))
