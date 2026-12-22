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
from dataclasses import dataclass, fields
from importlib.metadata import version
from itertools import pairwise

import numpy as np
from qdk.estimator import LogicalCounts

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
        """Do this work and then ``other``, reusing the qubits."""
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
            "qubitParams": {"name": profile.qubit},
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
        qdk_version=version("qdk"),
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


@dataclass(frozen=True)
class CostModel:
    """How each logical count of one repeated step grows with the number of rows."""

    #: One set of growth coefficients per LogicalCost field.
    coefficients: tuple[tuple[float, ...], ...]

    def predict(self, rows: int) -> LogicalCost:
        """The step's cost at ``rows``, rounded to whole operations."""
        terms = _growth_terms(rows)
        counts = [
            round(sum(c * t for c, t in zip(row, terms, strict=True))) for row in self.coefficients
        ]
        if min(counts) < 0:
            raise ValueError(f"The fitted costs are negative at {rows} rows: {counts}.")
        return LogicalCost(*counts)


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
    counts = np.array([tuple(cost.to_counts().values()) for cost in costs.values()], dtype=float)
    scale = np.abs(terms).max(axis=0)
    solution = np.linalg.lstsq(terms / scale, counts, rcond=None)[0] / scale[:, None]
    # These circuits do a whole number of operations per row, block or address qubit. Remove the
    # rounding noise around those whole numbers, or a trillion rows would magnify it.
    whole = np.round(solution)
    solution = np.where(np.abs(solution - whole) < 1e-6, whole, solution)
    worst = np.abs(terms @ solution - counts).max()
    if worst > 0.5:
        raise ValueError(f"The costs do not follow the expected growth (off by {worst:.2f}).")
    return CostModel(tuple(tuple(float(v) for v in row) for row in solution.T))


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
