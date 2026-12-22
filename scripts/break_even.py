"""Work out when quantum would beat DuckDB at WHERE, MIN and COUNT, and what would have to change.

Every quantum number is one whole run: Q# circuit counts for one step, times the steps in the run,
through the QDK's estimator. Every ordinary number is a committed DuckDB timing. Nothing here draws
random numbers except the COUNT schedule, which has a fixed seed, so results repeat exactly.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache, partial
from importlib.metadata import version
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

from count_estimation import measure_work, shots_cost
from qdk import Context
from where_search import ESTIMATE_BOUND, RESULTS, ROOT, VALUE_BITS, filter_cost, write

from reality_checks.data_warehouse.break_even import (
    Classical,
    growth_power,
    known_match_steps,
    minimum_steps,
    reliability_needed,
    rows_within,
    speed_up_needed,
    time_at,
    unknown_match_steps,
)
from reality_checks.data_warehouse.classical import TRILLION, Speed, Timing, read_timings
from reality_checks.shared.resource_estimates import (
    ESTIMATOR_API,
    PROFILES,
    Estimate,
    HardwareProfile,
    LogicalCost,
    break_even,
    estimate,
    fit_costs,
    fit_swap_costs,
    improved,
)

TIMINGS = RESULTS / "classical-timings.csv"
CURVES = RESULTS / "break-even-estimates.csv"
TABLE = RESULTS / "break-even.csv"
SENSITIVITY = RESULTS / "break-even-sensitivity.csv"

FITTED_BITS = range(10, 15)  # tables with real reads that are counted directly
FITTED_SWAP_BITS = (3, 4, 5)
SIZES = [2**bits for bits in range(10, 61, 2)]  # a thousand rows to a million trillion
CURVE_SIZES = [size for size in SIZES if size <= TRILLION]
LOADINGS = ("row by row", "select-swap", "free")

HOUR = 3600
DEADLINES = {"working day": 8 * HOUR, "week": 7 * 24 * HOUR, "month": 30 * 24 * HOUR}
DEADLINE_SIZES = [size for size in SIZES if 2**44 <= size <= 2**54]  # tables DuckDB scans by then
MORE_RELIABLE = (1, 10, 100, 1000, 10**4, 10**6)
#: Rounded so that results match on every operating system.
DIGITS = 5

# --- What one step costs --------------------------------------------------------------------------


@dataclass(frozen=True)
class Read:
    """One Grover step and one plain filter check at one table size, with one way of reading."""

    step: LogicalCost
    step_below: LogicalCost  # for MIN, whose filter is "less than"
    check: LogicalCost
    swap_bits: int | None = None  # the block holds 2^swap_bits rows

    @classmethod
    def of(cls, costs: Iterable[LogicalCost], swap_bits: int | None = None) -> Read:
        """Put costs listed in the order of ``UNITS`` in their places."""
        step, step_below, check = costs
        return cls(step, step_below, check, swap_bits)


def swap_cost(context: Context, bits: int, swap_bits: int, whole: bool, below: bool) -> LogicalCost:
    """Count one step or check with a select-swap read of a table of 2^bits random 32-bit values."""
    random = Random(bits)
    table = [2**VALUE_BITS - 1] + [random.randrange(2**VALUE_BITS) for _ in range(2**bits - 1)]
    operation = context.code.RealityChecks.DataWarehouse.EstimateSwapFilter
    return LogicalCost.from_counts(
        context.logical_counts(
            operation, table, swap_bits, VALUE_BITS, ESTIMATE_BOUND, below, whole
        )
    )


def time_steps(cost: LogicalCost) -> int:
    """The estimator's logical depth: three steps for each CCZ and one for each measurement."""
    return 3 * cost.ccz_gates + cost.measurements


UNITS = ((True, False), (True, True), (False, False))  # whole step?, "less than" filter?


def reads(context: Context) -> dict[str, dict[int, Read]]:
    """Cost each way of reading at every size: by fitted growth, or directly when reads are free."""
    by_row = [
        fit_costs({2**b: filter_cost(context, b, False, *unit) for b in FITTED_BITS})
        for unit in UNITS
    ]
    by_swap = [
        fit_swap_costs(
            {
                (2**b, k): swap_cost(context, b, k, *unit)
                for b in FITTED_BITS
                for k in FITTED_SWAP_BITS
            }
        )
        for unit in UNITS
    ]
    found: dict[str, dict[int, Read]] = {loading: {} for loading in LOADINGS}
    for rows in SIZES:
        bits = rows.bit_length() - 1
        found["row by row"][rows] = Read.of(model.predict(rows) for model in by_row)
        # Smallest number of time steps, then fewest qubits.
        options = range(3, bits + 1)
        best = min(options, key=lambda k: (time_steps(by_swap[0].predict(rows, k)), k))
        found["select-swap"][rows] = Read.of((m.predict(rows, best) for m in by_swap), best)
        found["free"][rows] = Read.of(filter_cost(context, bits, True, *unit) for unit in UNITS)
    return found


# --- Whole runs -----------------------------------------------------------------------------------


BEST_CASE = "WHERE, 1 match, number known"
REALISTIC = "WHERE, 1 match, number unknown"
NO_MATCH = "WHERE, no match"


def runs() -> dict[str, Callable[[int, Read], LogicalCost]]:
    """The work of one complete run of each query."""
    count = {precision: measure_work(precision) for precision in (0.01, 0.001)}

    def counting(precision: float) -> Callable[[int, Read], LogicalCost]:
        work = count[precision]
        return lambda _, read: shots_cost(read.step, read.check, work.grover_steps, work.shots)

    return {
        BEST_CASE: lambda n, r: r.step.repeated(known_match_steps(n)),
        REALISTIC: lambda n, r: r.step.repeated(unknown_match_steps(n, 1)),
        NO_MATCH: lambda n, r: r.step.repeated(unknown_match_steps(n, 0)),
        "MIN": lambda n, r: r.step_below.repeated(minimum_steps(n)),
        "COUNT within 1%": counting(0.01),
        "COUNT within 0.1%": counting(0.001),
    }


@dataclass(frozen=True)
class Curve:
    """One query, read one way, on one kind of hardware, at every table size."""

    query: str
    loading: str
    profile: HardwareProfile
    estimates: Sequence[Estimate]
    swap_bits: Sequence[int | None]

    @property
    def seconds(self) -> list[float]:
        return [one.runtime_seconds for one in self.estimates]


def curves(work: Mapping[str, Mapping[int, Read]]) -> list[Curve]:
    """Estimate every whole run. Each may fail 1 time in 1,000, counted over the whole run."""
    return [
        Curve(
            query,
            loading,
            profile,
            [estimate(rows, run(rows, work[loading][rows]), profile) for rows in SIZES],
            [work[loading][rows].swap_bits for rows in SIZES],
        )
        for query, run in runs().items()
        for loading in LOADINGS
        for profile in PROFILES
    ]


# --- Comparing with DuckDB ------------------------------------------------------------------------


def classical() -> dict[tuple[str, str], Classical]:
    """The ordinary way to answer each query, from the committed timings on evenly spread values."""
    timings = [t for t in read_timings(TIMINGS) if t.distribution == "uniform"]

    def named(query: str) -> list[Timing]:
        return [timing for timing in timings if timing.query == query]

    exact = Classical.scan(named("count"))
    return {
        (BEST_CASE, "scan"): Classical.scan(named("first match")),
        (REALISTIC, "scan"): Classical.scan(named("first match")),
        (NO_MATCH, "scan"): Classical.scan(named("no match")),
        ("MIN", "scan"): Classical.scan(named("minimum")),
        ("COUNT within 1%", "exact count"): exact,
        ("COUNT within 1%", "random sample"): Classical.sample(named("block sample, 100,000 rows")),
        ("COUNT within 0.1%", "exact count"): exact,
        ("COUNT within 0.1%", "random sample"): Classical.sample(
            named("block sample, 1,000,000 rows")
        ),
    }


def rounded(value: float | None) -> float | str:
    """Keep a few significant figures, or leave the cell empty."""
    return "" if value is None else float(f"{value:.{DIGITS}g}")


def curve_records(found: Sequence[Curve]) -> list[dict[str, Any]]:
    """Every whole-run estimate up to a trillion rows."""
    return [
        {
            "query": curve.query,
            "loading": curve.loading,
            "profile": curve.profile.name,
            "rows": one.rows,
            "quantum_seconds": rounded(one.runtime_seconds),
            "t_count": one.t_count,
            "code_distance": one.code_distance,
            "logical_qubits": one.logical_qubits,
            "physical_qubits": one.physical_qubits,
            "swap_block_rows": "" if swap_bits is None else 2**swap_bits,
            "error_budget": one.error_budget,
            "qdk_version": one.qdk_version,
        }
        for curve in found
        for one, swap_bits in zip(curve.estimates, curve.swap_bits, strict=True)
        if one.rows in CURVE_SIZES
    ]


def compare(
    query: str, method: str, loading: str, profile: str, seconds: Sequence[float], rival: Classical
) -> dict[str, Any]:
    """Where one quantum line crosses the ordinary one, and how they compare at 2^40 rows."""

    def crossing(speed: Speed) -> tuple[float | None, float | None]:
        rows = break_even(SIZES, seconds, [speed.seconds(size) for size in SIZES])
        return rows, None if rows is None else time_at(rows, SIZES, seconds)

    (rows, at), (slow_rows, slow_at) = crossing(rival.fast), crossing(rival.slow)
    trillion = seconds[SIZES.index(TRILLION)]
    return {
        "query": query,
        "ordinary_method": method,
        "loading": loading,
        "profile": profile,
        "break_even_rows": rounded(rows),
        "break_even_seconds": rounded(at),
        "break_even_rows_slow_runner": rounded(slow_rows),
        "break_even_seconds_slow_runner": rounded(slow_at),
        "quantum_seconds_at_2^40": rounded(trillion),
        "ordinary_seconds_at_2^40": rounded(rival.fast.seconds(TRILLION)),
        "ordinary_seconds_slow_runner_at_2^40": rounded(rival.slow.seconds(TRILLION)),
        "times_slower_at_2^40": rounded(trillion / rival.fast.seconds(TRILLION)),
        "growth_power": rounded(growth_power(SIZES[-11:], seconds[-11:])),
        "largest_rows_checked": SIZES[-1],
        "qdk_version": version("qdk"),
        "estimator_api": ESTIMATOR_API,
    }


#: Figure 5 of Qute (arXiv:2602.14699v1) marks its crossover: 219 seconds at 2^30 rows.
QUTE_SECONDS, QUTE_ROWS = 219, 2**30
PHYSICAL_OPERATION_SECONDS = 50e-9  # the QDK's fast gates


def table_records(
    found: Sequence[Curve], work: Mapping[str, Mapping[int, Read]]
) -> list[dict[str, Any]]:
    """The break-even table, then two lines that help to compare with Qute's published result."""
    rivals = classical()
    records = [
        compare(query, method, curve.loading, curve.profile.name, curve.seconds, rival)
        for (query, method), rival in rivals.items()
        for curve in found
        if curve.query == query
    ]
    bare = [
        time_steps(work["free"][rows].step.repeated(known_match_steps(rows)))
        * PHYSICAL_OPERATION_SECONDS
        for rows in SIZES
    ]
    qute = [QUTE_SECONDS * math.sqrt(rows / QUTE_ROWS) for rows in SIZES]
    rival = rivals[BEST_CASE, "scan"]
    return [
        *records,
        compare(BEST_CASE, "scan", "free", "no error correction, 50 ns a step", bare, rival),
        compare(BEST_CASE, "scan", "as Qute", "Qute's 219 s at 2^30, by square root", qute, rival),
    ]


# --- What would have to change? -------------------------------------------------------------------


def check_that_time_scales(loading: str, profile: HardwareProfile, run: LogicalCost) -> None:
    """Prove with the estimator's own settings that quicker operations shorten a run in proportion.

    The estimator keeps times as whole nanoseconds, so it cannot be asked about operations far
    quicker than that. This checks the rule at every speed it can represent, and stops if it fails.
    """
    before = estimate(1, run, profile)
    for faster in (2, 5, 10, 50):
        after = estimate(1, run, improved(profile, faster=faster))
        if not (
            math.isclose(after.runtime_seconds * faster, before.runtime_seconds, rel_tol=1e-9)
            and after.physical_qubits == before.physical_qubits
        ):
            raise ArithmeticError(f"{loading} on {profile.name} does not scale at {faster}×.")


def times_if_more_reliable(
    jobs: Mapping[int, LogicalCost], profile: HardwareProfile
) -> Callable[[float], list[float]]:
    """Run times at every size when every error rate is divided by a factor."""

    @cache
    def times(factor: float) -> list[float]:
        better = improved(profile, more_reliable=factor)
        return [estimate(rows, job, better).runtime_seconds for rows, job in jobs.items()]

    return times


def sensitivity_records(work: Mapping[str, Mapping[int, Read]]) -> list[dict[str, Any]]:
    """What the best case for quantum needs, by deadline, read, hardware and error rate."""
    rival = classical()[BEST_CASE, "scan"]
    records = []
    for loading in LOADINGS:
        jobs = {
            rows: work[loading][rows].step.repeated(known_match_steps(rows))
            for rows in DEADLINE_SIZES
        }
        lines = [(profile, times_if_more_reliable(jobs, profile)) for profile in PROFILES]
        for (profile, times), (name, deadline) in product(lines, DEADLINES.items()):
            check_that_time_scales(loading, profile, jobs[2**50])
            rows = rows_within(rival.fast, deadline)
            on_that_table = partial(_time_on_table, rows, times)
            alone = reliability_needed(on_that_table, deadline)
            records += [
                {
                    "query": BEST_CASE,
                    "loading": loading,
                    "profile": profile.name,
                    "deadline": name,
                    "deadline_seconds": deadline,
                    "table_rows": rounded(rows),
                    "times_more_reliable": factor,
                    "quantum_seconds": rounded(on_that_table(factor)),
                    "speed_up_needed": rounded(
                        speed_up_needed(deadline, rival.fast, DEADLINE_SIZES, times(factor))
                    ),
                    "speed_up_needed_slow_runner": rounded(
                        speed_up_needed(deadline, rival.slow, DEADLINE_SIZES, times(factor))
                    ),
                    "reliability_needed_alone": rounded(alone),
                    "growth_power": rounded(growth_power(DEADLINE_SIZES, times(factor))),
                    "qdk_version": version("qdk"),
                    "estimator_api": ESTIMATOR_API,
                }
                for factor in MORE_RELIABLE
            ]
    return records


def _time_on_table(rows: float, times: Callable[[float], list[float]], factor: float) -> float:
    return time_at(rows, DEADLINE_SIZES, times(factor))


def build() -> dict[Path, list[dict[str, Any]]]:
    """Everything that goes in the three results files."""
    work = reads(Context(project_root=str(ROOT / "quantum/data-warehouse")))
    found = curves(work)
    return {
        CURVES: curve_records(found),
        TABLE: table_records(found, work),
        SENSITIVITY: sensitivity_records(work),
    }


if __name__ == "__main__":
    for path, records in build().items():
        write(path, records)
