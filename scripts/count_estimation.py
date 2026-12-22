"""Compare exact, sampled and quantum COUNT on small tables, and cost it on 16 to 4,096 rows."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from functools import partial
from importlib.metadata import version
from random import Random
from typing import Any

from qdk import Context
from where_search import (
    BOUND,
    ESTIMATE_BITS,
    RESULTS,
    ROOT,
    VALUE_BITS,
    filter_cost,
    small_table,
    write,
)

from reality_checks.data_warehouse.count import (
    QuantumCount,
    SampledCount,
    estimate_count,
    filter_calls,
    sample_count,
    sample_size,
)
from reality_checks.shared.amplitude_estimation import estimate_amplitude
from reality_checks.shared.resource_estimates import Estimate, LogicalCost, sweep

COUNTS = RESULTS / "count-comparison.csv"
ESTIMATES = RESULTS / "count-estimates.csv"

ALPHA = 0.05
CASES = ((6, 2), (8, 3), (16, 3))  # rows, and how many of them match
PRECISIONS = (0.1, 0.05, 0.03)
QUANTUM_RUNS = 8  # simulating a table lookup is slow
SAMPLED_RUNS = 200

ESTIMATE_PRECISIONS = (0.1, 0.01, 0.001)
ESTIMATE_SHARE = 0.1  # the DuckDB baseline's COUNT also matches about one row in ten
ESTIMATE_RUNS = 20


Counts = Sequence[QuantumCount] | Sequence[SampledCount]


def holding(results: Counts, truth: int) -> int:
    """How many of the intervals contain the true count."""
    return sum(result.low <= truth <= result.high for result in results)


def mean_error(results: Counts, truth: int) -> float:
    """The average gap between the estimate and the true count, in rows."""
    return round(sum(abs(result.estimate - truth) for result in results) / len(results), 4)


def measure() -> list[dict[str, Any]]:
    """Count the same small tables by sampling and by amplitude estimation, with fixed seeds."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    context.set_quantum_seed(7)
    random = Random(7)
    records = []
    sample_rows = {precision: sample_size(precision, ALPHA) for precision in PRECISIONS}
    for rows, matches in CASES:
        for precision in PRECISIONS:
            sampled = [
                sample_count(
                    small_table(rows, matches, random),
                    BOUND,
                    sample_rows[precision],
                    random,
                    alpha=ALPHA,
                )
                for _ in range(SAMPLED_RUNS)
            ]
            quantum = [
                estimate_count(
                    context, small_table(rows, matches, random), BOUND, precision, alpha=ALPHA
                )
                for _ in range(QUANTUM_RUNS)
            ]
            records.append(
                {
                    "rows": rows,
                    "exact_count": matches,
                    "target_precision": precision,
                    "confidence": 1 - ALPHA,
                    "exact_rows_read": rows,
                    "sampled_rows_read": sample_rows[precision],
                    "sampled_runs": SAMPLED_RUNS,
                    "sampled_runs_containing_truth": holding(sampled, matches),
                    "sampled_mean_error": mean_error(sampled, matches),
                    "quantum_runs": QUANTUM_RUNS,
                    "quantum_runs_containing_truth": holding(quantum, matches),
                    "quantum_mean_error": mean_error(quantum, matches),
                    "mean_oracle_calls": round(
                        sum(q.oracle_calls for q in quantum) / QUANTUM_RUNS, 1
                    ),
                    "mean_shots": round(sum(q.shots for q in quantum) / QUANTUM_RUNS, 1),
                    "largest_grover_steps": max(q.largest_power for q in quantum),
                    "qdk_version": version("qdk"),
                    "simulator": "qdk.Context sparse state",
                }
            )
    return records


@dataclass(frozen=True)
class Work:
    """The size of one COUNT, averaged over real runs of the estimator."""

    grover_steps: int
    shots: int
    #: The most Grover steps that any run used in one shot.
    longest_shot_steps: int


def measure_work(precision: float) -> Work:
    """Run amplitude estimation at the target precision and see how much work it asks for.

    The choice of steps and shots depends only on the share of rows that match and the precision,
    not on the number of rows. So the runs use the shared one-qubit circuit, which gives a good
    result exactly as often as a table with that share would, and is quick at ±0.1%.
    """
    context = Context(project_root=str(ROOT / "quantum/shared"))
    context.set_quantum_seed(7)
    rotation = context.code.RealityChecks.Shared.CountGoodRotation
    angle = math.asin(math.sqrt(ESTIMATE_SHARE))
    results = [
        estimate_amplitude(partial(rotation, angle), precision, ALPHA) for _ in range(ESTIMATE_RUNS)
    ]
    steps = sum(filter_calls(result) - result.shots for result in results)
    return Work(
        grover_steps=math.ceil(steps / ESTIMATE_RUNS),
        shots=math.ceil(sum(result.shots for result in results) / ESTIMATE_RUNS),
        longest_shot_steps=max(result.largest_power for result in results),
    )


def shots_cost(step: LogicalCost, readout: LogicalCost, steps: int, shots: int) -> LogicalCost:
    """The work of ``shots`` shots that use ``steps`` Grover steps between them.

    A Grover step calls the filter oracle once. Each shot calls it once more to read out the
    answer. Preparing and measuring the row numbers is left out, as in the MIN estimates.
    """
    return step.repeated(steps).then(readout.repeated(shots))


def logical_depth(cost: LogicalCost) -> int:
    """Logical time steps, by the QDK's rule: three for each CCZ and one for everything else."""
    if cost.rotations:
        raise ValueError("The filter should not need arbitrary rotations.")
    return cost.measurements + cost.t_gates + 3 * (cost.ccz_gates + cost.ccix_gates)


def whole_run(longest: Estimate, longest_shot: LogicalCost, run: LogicalCost) -> Estimate:
    """Stretch the estimate for the longest shot to cover every shot of a run.

    A COUNT is hundreds of separate circuits run one after another. Each starts from fresh qubits,
    so errors cannot build up from one shot to the next, and a machine only needs error correction
    strong enough for its longest circuit. That circuit sets the code distance and the number of
    physical qubits, and is allowed to fail 1 time in 1,000. The runtime is then the time steps of
    *all* the shots at that setting, because they share one machine.

    This accepts that some shots in a long run may fail. A failure is one wrong yes or no among
    hundreds. It moves the chance of a match by at most 1 in 1,000, far less than the interval
    already allows for, and ``tests/test_count_estimation.py`` checks that the interval survives
    it. Demanding that no shot fails would mean sizing the machine as if the run were one long
    circuit. The tests compare the two.
    """
    return replace(
        longest,
        t_count=run.t_gates + 4 * (run.ccz_gates + run.ccix_gates),
        runtime_seconds=round(
            longest.runtime_seconds * logical_depth(run) / logical_depth(longest_shot), 9
        ),
    )


def cost() -> list[dict[str, Any]]:
    """Estimate a whole COUNT at each precision, with both loading assumptions."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    work = {precision: measure_work(precision) for precision in ESTIMATE_PRECISIONS}
    sample_rows = {precision: sample_size(precision, ALPHA) for precision in ESTIMATE_PRECISIONS}
    records = []
    for loading in ("costed", "free"):
        parts = {
            2**bits: tuple(
                filter_cost(context, bits, loading == "free", whole_step)
                for whole_step in (True, False)
            )
            for bits in ESTIMATE_BITS
        }
        for precision, amount in work.items():
            longest = {
                rows: shots_cost(step, readout, amount.longest_shot_steps, 1)
                for rows, (step, readout) in parts.items()
            }
            for sized in sweep(longest):
                step, readout = parts[sized.rows]
                run = shots_cost(step, readout, amount.grover_steps, amount.shots)
                row = asdict(whole_run(sized, longest[sized.rows], run))
                records.append(
                    {
                        "loading": loading,
                        "value_bits": VALUE_BITS,
                        "target_precision": precision,
                        "matching_share": ESTIMATE_SHARE,
                        "oracle_calls": amount.grover_steps + amount.shots,
                        "shots": amount.shots,
                        "longest_shot_grover_steps": amount.longest_shot_steps,
                        "random_sample_rows": sample_rows[precision],
                        "error_budget_per_shot": row.pop("error_budget"),
                        **row,
                    }
                )
    return records


if __name__ == "__main__":
    write(COUNTS, measure())
    write(ESTIMATES, cost())
