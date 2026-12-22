"""Put published attack estimates on the same hardware assumptions.

Each paper in ``attack_costs.csv`` assumes its own hardware, so their physical qubits and runtimes
cannot be compared. This takes only the logical totals a paper prints (qubits and costly gates) and
sizes them all on the shared hardware profiles.

It is arithmetic on published totals. The method is Microsoft's: ``AccountForEstimates`` tells the
QDK resource estimator about work that was counted elsewhere. No attack is implemented here.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from qdk import Context
from qdk.estimator import LogicalCounts

from reality_checks.shared.resource_estimates import (
    PROFILES,
    HardwareProfile,
    LogicalCost,
    estimate,
)
from reality_checks.uk_quantum_safe.evidence import AttackCost

#: Which estimator input each published gate count goes into.
#:
#: * A Toffoli gate is a CCZ gate plus two cheap gates, so the counts are the same.
#: * A T count goes in as it is. It is never converted to Toffolis.
#: * ``Toffoli+T/2`` cannot be split, because the dataset holds only the total. Every unit is
#:   charged as a CCZ gate. The estimator charges four T states for that, but a unit of T/2 is two T
#:   gates and needs only two. So the result can be slightly too high, never too low.
ESTIMATOR_INPUTS = {"Toffoli": "cczCount", "T": "tCount", "Toffoli+T/2": "cczCount"}

#: What an estimated runtime covers. It always follows from what the paper's gate count covers.
RUNTIME_COVERS = {
    "per_run": "one run",
    "per_block": "one block (half of a run)",
    "expected": "average total including failed runs",
}

#: The accepted chance that errors spoil the whole calculation, as in the other experiments.
ERROR_BUDGET = 0.001


@dataclass(frozen=True)
class CommonEstimate:
    """One published estimate on one hardware profile."""

    id: str
    target: str
    logical_qubits: int
    gate_count: int
    gate_type: str
    estimator_input: str
    gate_count_basis: str
    counts_bound: str
    profile: str
    error_budget: float
    code_distance: int
    physical_qubits: int
    runtime_hours: float
    runtime_covers: str
    qdk_version: str
    estimator_api: str


def skip_reason(cost: AttackCost) -> str | None:
    """Why a row cannot be used, or ``None`` if it can."""
    missing = [
        name
        for name, value in (
            ("logical qubit count", cost.logical_qubits),
            ("gate count", cost.gate_count),
        )
        if value is None
    ]
    return f"No {' or '.join(missing)} in the dataset" if missing else None


def published_cost(cost: AttackCost) -> LogicalCost:
    """The totals a paper gives, in the form the estimator takes. Nothing else is filled in."""
    if cost.logical_qubits is None or cost.gate_count is None or cost.gate_type is None:
        raise ValueError(f"{cost.id}: {skip_reason(cost)}")
    if ESTIMATOR_INPUTS[cost.gate_type] == "tCount":
        return LogicalCost(cost.logical_qubits, t_gates=cost.gate_count)
    return LogicalCost(cost.logical_qubits, ccz_gates=cost.gate_count)


def accounted_cost(context: Context, supplied: LogicalCost) -> LogicalCost:
    """Pass the totals through the Q# wrapper and return what the QDK says it was given.

    ``context`` is for the ``quantum/uk-quantum-safe`` project.
    """
    operation = context.code.RealityChecks.UkQuantumSafe.AccountForPublishedTotals
    reported = LogicalCost.from_counts(
        context.logical_counts(operation, supplied.qubits, supplied.t_gates, supplied.ccz_gates)
    )
    if reported != supplied:
        raise ValueError(f"The QDK reported {reported}, but was given {supplied}.")
    return reported


def compare(
    context: Context, costs: Iterable[AttackCost], profiles: Sequence[HardwareProfile] = PROFILES
) -> list[CommonEstimate]:
    """Size every usable row on every hardware profile. Rows with a missing count are left out."""
    results = []
    for cost in costs:
        if cost.gate_type is None or cost.gate_count_basis is None or skip_reason(cost):
            continue
        logical = accounted_cost(context, published_cost(cost))
        for profile in profiles:
            sized = estimate(1, logical, profile, ERROR_BUDGET)
            results.append(
                CommonEstimate(
                    id=cost.id,
                    target=cost.target,
                    logical_qubits=logical.qubits,
                    gate_count=logical.t_gates + logical.ccz_gates,
                    gate_type=cost.gate_type,
                    estimator_input=ESTIMATOR_INPUTS[cost.gate_type],
                    gate_count_basis=cost.gate_count_basis,
                    counts_bound=cost.counts_bound,
                    profile=profile.name,
                    error_budget=ERROR_BUDGET,
                    code_distance=sized.code_distance,
                    physical_qubits=sized.physical_qubits,
                    runtime_hours=sized.runtime_seconds / 3600,
                    runtime_covers=RUNTIME_COVERS[cost.gate_count_basis],
                    qdk_version=sized.qdk_version,
                    estimator_api=sized.estimator_api,
                )
            )
    return results


# --- Checking the method against a paper's own answer --------------------------------------------


@dataclass(frozen=True)
class CheckResult:
    """The estimator's answer on a paper's own assumptions, before and after one correction."""

    gate_timing: str
    code_distance: int
    factories: int
    physical_qubits: int
    runtime_hours: float


def matching_profile(cost: AttackCost, base: HardwareProfile) -> HardwareProfile:
    """``base`` with its gates slowed so that one round of error checking takes the row's time.

    The QDK's surface code takes four two-qubit gates and two measurements a round. A measurement
    takes two gate times in the QDK's fast profiles, so a round is eight gate times.
    """
    if cost.cycle_time_us is None:
        raise ValueError(f"{cost.id}: no cycle time in the dataset")
    gate = round(cost.cycle_time_us * 1000 / 8)
    if gate < 1 or not math.isclose(8 * gate, cost.cycle_time_us * 1000):
        raise ValueError(f"{cost.cycle_time_us} µs is not eight whole-nanosecond gates.")
    times = {
        "oneQubitGateTime": gate,
        "twoQubitGateTime": gate,
        "tGateTime": gate,
        "oneQubitMeasurementTime": 2 * gate,
    }
    changes = tuple((name, f"{value} ns") for name, value in times.items())
    return replace(base, name=f"{base.name}, {cost.cycle_time_us:g} µs rounds", changes=changes)


def check_against_paper(
    cost: AttackCost, base: HardwareProfile, error_budget: float
) -> tuple[CheckResult, CheckResult]:
    """Size a row on its own assumptions, with the estimator's gate timing and then the paper's.

    The estimator finishes each Toffoli gate before starting the next, and gives each one three
    logical cycles. The 2019 paper instead limits its additions by the *reaction time*, how long it
    takes to measure a qubit and act on the result. The second answer allows one reaction time for
    each gate. It keeps the estimator's code distance and adds enough of the estimator's own T
    factories to keep up.
    """
    if cost.reaction_time_us is None:
        raise ValueError(f"{cost.id}: no reaction time in the dataset")
    logical = published_cost(cost)
    profile = matching_profile(cost, base)
    # The shared estimate checks for overflow, but does not report the factories.
    sized = estimate(1, logical, profile, error_budget)
    result = LogicalCounts(logical.to_counts()).estimate(
        {
            "qubitParams": {"name": profile.qubit, **dict(profile.changes)},
            "qecScheme": {"name": profile.code},
            "errorBudget": error_budget,
        }
    )
    breakdown, factory = result["physicalCounts"]["breakdown"], result["tfactory"]
    own = CheckResult(
        gate_timing="estimator: three logical cycles each",
        code_distance=int(result["logicalQubit"]["codeDistance"]),
        factories=int(breakdown["numTfactories"]),
        physical_qubits=int(result["physicalCounts"]["physicalQubits"]),
        runtime_hours=float(result["physicalCounts"]["runtime"]) / 3.6e12,
    )
    if own.code_distance != sized.code_distance or not math.isclose(
        own.runtime_hours, sized.runtime_seconds / 3600, rel_tol=1e-6
    ):
        raise ValueError("The two routes through the estimator disagree.")

    nanoseconds = (logical.ccz_gates + logical.t_gates) * cost.reaction_time_us * 1000
    states = int(breakdown["numTstates"])
    factories = math.ceil(
        states * float(factory["runtime"]) / (float(factory["numTstates"]) * nanoseconds)
    )
    reaction_limited = CheckResult(
        gate_timing="paper: one reaction time each",
        code_distance=own.code_distance,
        factories=factories,
        physical_qubits=int(breakdown["physicalQubitsForAlgorithm"])
        + factories * int(factory["physicalQubits"]),
        runtime_hours=nanoseconds / 3.6e12,
    )
    return own, reaction_limited
