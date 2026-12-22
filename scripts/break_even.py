"""Work out when quantum would beat DuckDB at WHERE, MIN and COUNT, and what would have to change.

Every quantum number is one whole run: Q# circuit counts for one step, times the steps in the run,
through the QDK's estimator. Every ordinary number is a committed DuckDB timing. The random tables
and the COUNT schedule use fixed seeds, so results repeat exactly.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

from count_estimation import measure_work, whole_run
from matplotlib.figure import Figure
from qdk import Context
from where_search import ESTIMATE_BOUND, RESULTS, ROOT, VALUE_BITS, filter_cost, write

from reality_checks.data_warehouse.break_even import (
    Classical,
    Scan,
    Timed,
    growth_power,
    known_match_steps,
    minimum_steps,
    reliability_needed,
    rows_within,
    sample_or_count,
    speed_up_needed,
    time_at,
    unknown_match_steps,
)
from reality_checks.data_warehouse.classical import TRILLION, Timing, read_timings
from reality_checks.shared.charts import (
    CLASSICAL,
    COLOURS,
    MARKERS,
    line_style,
    plot_break_even,
)
from reality_checks.shared.resource_estimates import (
    ESTIMATOR_API,
    PROFILES,
    QDK_VERSION,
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
CURVES_CHART = RESULTS / "break-even-curves.png"
TABLE_CHART = RESULTS / "break-even-gap.png"
SENSITIVITY_CHART = SENSITIVITY.with_suffix(".png")

FITTED_BITS = range(10, 15)  # tables with real reads that are counted directly
FITTED_SWAP_BITS = (3, 4, 5)
SIZES = [2**bits for bits in range(10, 61, 2)]  # a thousand rows to a million trillion
CURVE_SIZES = [size for size in SIZES if size <= TRILLION]
LOADINGS = ("row by row", "select-swap", "free")

HOUR = 3600
DEADLINES = {"working day": 8 * HOUR, "week": 7 * 24 * HOUR, "month": 30 * 24 * HOUR}
DEADLINE_SIZES = [size for size in SIZES if 2**44 <= size <= 2**54]  # tables DuckDB scans by then
#: The last is close to never. Only whole powers of ten are tried, because the estimator can take
#: minutes or more over T gates whose error rate is a few in a hundred.
MORE_RELIABLE = (1, 10, 100, 1000, 10**4, 10**6, 10**15)
#: Rounded so that results match on every operating system.
DIGITS = 5

# --- What one step costs --------------------------------------------------------------------------


@dataclass(frozen=True)
class Read:
    """One Grover step at one table size, with one way of reading."""

    step: LogicalCost
    step_below: LogicalCost  # for MIN, whose filter is "less than"
    swap_bits: int | None = None  # the block holds 2^swap_bits rows

    @classmethod
    def of(cls, costs: Iterable[LogicalCost], swap_bits: int | None = None) -> Read:
        """Put costs listed in the order of ``UNITS`` in their places."""
        step, step_below = costs
        return cls(step, step_below, swap_bits)


def swap_cost(context: Context, bits: int, swap_bits: int, below: bool = False) -> LogicalCost:
    """Count one Grover step with a select-swap read of a table of 2^bits random 32-bit values."""
    random = Random(bits)
    table = [2**VALUE_BITS - 1] + [random.randrange(2**VALUE_BITS) for _ in range(2**bits - 1)]
    operation = context.code.RealityChecks.DataWarehouse.EstimateSwapFilter
    return LogicalCost.from_counts(
        context.logical_counts(operation, table, swap_bits, VALUE_BITS, ESTIMATE_BOUND, below, True)
    )


def time_steps(cost: LogicalCost) -> int:
    """The estimator's logical depth: three steps for each CCZ and one for each measurement."""
    return 3 * cost.ccz_gates + cost.measurements


UNITS = (False, True)  # is the filter "less than"? MIN's is


def reads(context: Context) -> dict[str, dict[int, Read]]:
    """Cost each way of reading at every size: by fitted growth, or directly when reads are free."""
    by_row = [
        fit_costs({2**b: filter_cost(context, b, False, True, unit) for b in FITTED_BITS})
        for unit in UNITS
    ]
    by_swap = [
        fit_swap_costs(
            {
                (2**b, k): swap_cost(context, b, k, unit)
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
        found["free"][rows] = Read.of(
            filter_cost(context, bits, True, True, unit) for unit in UNITS
        )
    return found


# --- Whole runs -----------------------------------------------------------------------------------


BEST_CASE = "WHERE, 1 match, number known"
REALISTIC = "WHERE, 1 match, number unknown"
NO_MATCH = "WHERE, no match"


@dataclass(frozen=True)
class Run:
    """The Grover steps in one run of a query, which may be split over many separate circuits."""

    steps: Callable[[int], int]
    #: The most steps in any one circuit.
    longest_circuit: Callable[[int], int]
    below: bool = False
    #: Whether only each circuit must stay within the error budget, instead of the whole run.
    sized_per_circuit: bool = False

    def estimate(
        self, rows: int, read: Read, profile: HardwareProfile, per_circuit: bool | None = None
    ) -> Estimate:
        """The time and size of a run, by its own error rule or the one asked for.

        COUNT is hundreds of independent circuits, each giving one yes or no, so it is sized for its
        longest one, as in ``scripts/count_estimation.py``. The other queries are held to the
        stricter rule that nothing in the whole run fails.
        """
        step = read.step_below if self.below else read.step
        run = step.repeated(self.steps(rows))
        if not (self.sized_per_circuit if per_circuit is None else per_circuit):
            return estimate(rows, run, profile)
        circuit = step.repeated(self.longest_circuit(rows))
        return whole_run(estimate(rows, circuit, profile), circuit, run)

    def cost_of_strictness(self, rows: int, read: Read, profile: HardwareProfile) -> float:
        """How many times longer a run takes if nothing in it may fail, not just no one circuit."""
        strict, loose = (self.estimate(rows, read, profile, rule) for rule in (False, True))
        return strict.runtime_seconds / loose.runtime_seconds


def runs() -> dict[str, Run]:
    """One complete run of each query."""

    def counting(precision: float) -> Run:
        work = measure_work(precision)
        return Run(
            lambda rows: work.grover_steps,
            lambda rows: work.longest_shot_steps,
            sized_per_circuit=True,
        )

    def one_search(rows: int) -> int:
        """The limit on the steps in one attempt of a search that does not know the matches."""
        return math.ceil(math.sqrt(rows))

    return {
        BEST_CASE: Run(known_match_steps, known_match_steps),
        REALISTIC: Run(lambda rows: unknown_match_steps(rows, 1), one_search),
        NO_MATCH: Run(lambda rows: unknown_match_steps(rows, 0), one_search),
        "MIN": Run(minimum_steps, one_search, below=True),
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
    #: See ``Run.cost_of_strictness``. At 2^40 rows.
    strictness: float

    @property
    def seconds(self) -> list[float]:
        return [one.runtime_seconds for one in self.estimates]


def curves(work: Mapping[str, Mapping[int, Read]]) -> list[Curve]:
    """Estimate every whole run, accepting 1 failure in 1,000."""
    found = []
    for (query, run), loading, profile in product(runs().items(), LOADINGS, PROFILES):
        at = work[loading]
        found.append(
            Curve(
                query,
                loading,
                profile,
                [run.estimate(rows, at[rows], profile) for rows in SIZES],
                [at[rows].swap_bits for rows in SIZES],
                run.cost_of_strictness(TRILLION, at[TRILLION], profile),
            )
        )
    return found


# --- Comparing with DuckDB ------------------------------------------------------------------------


def evenly_spread() -> list[Timing]:
    """The committed DuckDB timings on evenly spread values."""
    return [timing for timing in read_timings(TIMINGS) if timing.distribution == "uniform"]


def classical() -> dict[tuple[str, str], Classical]:
    """The ordinary way to answer each query, from the committed timings."""
    timings = evenly_spread()

    def named(query: str) -> list[Timing]:
        return [timing for timing in timings if timing.query == query]

    counting = named("count")
    exact = Scan.of(counting)
    return {
        (BEST_CASE, "scan"): Scan.of(named("first match")),
        (REALISTIC, "scan"): Scan.of(named("first match")),
        (NO_MATCH, "scan"): Scan.of(named("no match")),
        ("MIN", "scan"): Scan.of(named("minimum")),
        ("COUNT within 1%", "exact count"): exact,
        ("COUNT within 1%", "quickest of sample and count"): sample_or_count(
            counting, named("block sample, 100,000 rows")
        ),
        ("COUNT within 0.1%", "exact count"): exact,
        ("COUNT within 0.1%", "quickest of sample and count"): sample_or_count(
            counting, named("block sample, 1,000,000 rows")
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
            "qdk_version": one.qdk_version,
        }
        for curve in found
        for one, swap_bits in zip(curve.estimates, curve.swap_bits, strict=True)
        if one.rows in CURVE_SIZES
    ]


def compare(
    query: str,
    method: str,
    loading: str,
    profile: str,
    seconds: Sequence[float],
    rival: Classical,
) -> dict[str, Any]:
    """Where one quantum line crosses the ordinary one, and how they compare at 2^40 rows."""

    def crossing(speed: Timed) -> tuple[float | None, float | None]:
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
        "strict_rule_ratio_at_2^40": "",
        "largest_rows_checked": SIZES[-1],
        "qdk_version": QDK_VERSION,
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
        | {"strict_rule_ratio_at_2^40": rounded(curve.strictness)}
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


def sensitivity_records(work: Mapping[str, Mapping[int, Read]]) -> list[dict[str, Any]]:
    """What the best case for quantum needs, by deadline, read, hardware and error rate."""
    scan = Scan.of([timing for timing in evenly_spread() if timing.query == "first match"])
    records = []
    for loading, profile in product(LOADINGS, PROFILES):
        jobs = {
            rows: work[loading][rows].step.repeated(known_match_steps(rows))
            for rows in DEADLINE_SIZES
        }
        check_that_time_scales(loading, profile, jobs[2**50])
        times = {
            factor: [
                estimate(rows, job, improved(profile, more_reliable=factor)).runtime_seconds
                for rows, job in jobs.items()
            ]
            for factor in MORE_RELIABLE
        }
        for name, deadline in DEADLINES.items():
            table = rows_within(scan.fast, deadline)
            on_that_table = {f: time_at(table, DEADLINE_SIZES, t) for f, t in times.items()}
            records += [
                {
                    "query": BEST_CASE,
                    "loading": loading,
                    "profile": profile.name,
                    "deadline": name,
                    "deadline_seconds": deadline,
                    "table_rows": rounded(table),
                    "times_more_reliable": factor,
                    "quantum_seconds": rounded(on_that_table[factor]),
                    "speed_up_needed": rounded(
                        speed_up_needed(deadline, scan.fast, DEADLINE_SIZES, seconds)
                    ),
                    "speed_up_needed_slow_runner": rounded(
                        speed_up_needed(deadline, scan.slow, DEADLINE_SIZES, seconds)
                    ),
                    "reliability_enough_alone": reliability_needed(on_that_table, deadline) or "",
                    "growth_power": rounded(growth_power(DEADLINE_SIZES, seconds)),
                    "qdk_version": QDK_VERSION,
                    "estimator_api": ESTIMATOR_API,
                }
                for factor, seconds in times.items()
            ]
    return records


def build() -> dict[Path, list[dict[str, Any]]]:
    """Everything that goes in the three results files."""
    work = reads(Context(project_root=str(ROOT / "quantum/data-warehouse")))
    found = curves(work)
    return {
        CURVES: curve_records(found),
        TABLE: table_records(found, work),
        SENSITIVITY: sensitivity_records(work),
    }


# --- Charts ---------------------------------------------------------------------------------------

SHOWN = (
    "qubit_gate_us_e4/surface_code",
    "qubit_gate_ns_e3/surface_code",
    "qubit_gate_ns_e4/surface_code",
    "qubit_maj_ns_e6/floquet_code",
)
TYPICAL = "qubit_gate_ns_e4/surface_code"
PANELS = {
    "free": "If reading the table were free",
    "select-swap": "Real reads, select-swap",
    "row by row": "Real reads, row by row",
}


def draw_curves(records: Sequence[Mapping[str, Any]]) -> None:
    """The best case for WHERE against DuckDB, one panel for each way of reading the table."""
    labels = {profile.name: profile.label for profile in PROFILES}
    scan = classical()[BEST_CASE, "scan"]
    figure = Figure(figsize=(12, 5.4), layout="constrained")
    figure.get_layout_engine().set(wspace=0.08)  # type: ignore[union-attr, call-arg]
    panels = figure.subplots(1, 3, sharey=True)
    for axes, (loading, title) in zip(panels, PANELS.items(), strict=True):
        lines = {
            labels[name]: [
                float(r["quantum_seconds"])
                for r in records
                if (r["query"], r["loading"], r["profile"]) == (BEST_CASE, loading, name)
            ]
            for name in SHOWN
        }
        plot_break_even(
            axes,
            CURVE_SIZES,
            lines,
            [scan.fast.seconds(rows) for rows in CURVE_SIZES],
            "DuckDB on 4 cores, measured up to 100 million rows",
            [scan.slow.seconds(rows) for rows in CURVE_SIZES],
        )
        axes.set_title(title)
        axes.tick_params(axis="x", labelsize=8)
    for axes in panels[1:]:
        axes.set_ylabel("")
    figure.suptitle("WHERE with one match: quantum estimates against DuckDB")
    handles, names = panels[0].get_legend_handles_labels()
    figure.legend(handles, names, loc="outside lower center", ncols=3, frameon=False)
    figure.savefig(CURVES_CHART, dpi=150)


def draw_gap(records: Sequence[Mapping[str, Any]]) -> None:
    """How far behind DuckDB each query is at 2^40 rows, on one kind of hardware."""
    gap = "times_slower_at_2^40"
    rows = [r for r in records if r["profile"] == TYPICAL]
    names = list(dict.fromkeys((r["query"], r["ordinary_method"]) for r in rows))
    wording = {"exact count": "\nagainst counting", "scan": ""}
    figure = Figure(figsize=(10, 5.2), layout="constrained")
    axes = figure.subplots()
    for index, loading in enumerate(PANELS):
        found = {
            (r["query"], r["ordinary_method"]): float(r[gap])
            for r in rows
            if r["loading"] == loading
        }
        axes.plot(
            [found[name] for name in names],
            range(len(names)),
            linestyle="none",
            marker=MARKERS[index],
            color=COLOURS[index],
            markeredgecolor=CLASSICAL,
            markersize=9,
            label=PANELS[loading],
        )
    axes.axvline(1, color=CLASSICAL, linewidth=2)
    axes.text(0.6, -0.75, "quantum quicker", ha="right", color=CLASSICAL)
    axes.text(1.7, -0.75, "DuckDB quicker", ha="left", color=CLASSICAL)
    axes.set_yticks(
        range(len(names)),
        [query + wording.get(method, "\nagainst sampling") for query, method in names],
    )
    axes.set(xscale="log", xlabel="Quantum time ÷ DuckDB time", ylim=(len(names) - 0.5, -1.1))
    axes.set_xticks(*zip(*((10.0**p, name) for p, name in POWERS.items()), strict=True))
    axes.minorticks_off()
    axes.grid(alpha=0.25)
    axes.spines[["top", "right"]].set_visible(False)
    axes.set_title("A trillion rows, fast gates with 1 error in 10,000")
    figure.legend(loc="outside lower center", ncols=3, frameon=False)
    figure.savefig(TABLE_CHART, dpi=150)


POWERS = {-3: "1/1,000", 0: "1", 3: "1,000", 6: "1 million", 9: "1 billion", 12: "1 trillion"}


def draw_sensitivity(records: Sequence[Mapping[str, Any]]) -> None:
    """The speed-up needed as errors get rarer, for real and free reads."""
    figure = Figure(figsize=(9, 5), layout="constrained")
    axes = figure.subplots()
    factors = [factor for factor in MORE_RELIABLE if factor <= 10**6]
    lines = (
        ("select-swap", "working day", "Real reads (select-swap), within a working day"),
        ("free", "working day", "Free reads, within a working day"),
        ("free", "week", "Free reads, within a week"),
        ("free", "month", "Free reads, within a month"),
    )
    for index, (loading, deadline, label) in enumerate(lines):
        needed = [
            float(r["speed_up_needed"])
            for r in records
            if (r["loading"], r["deadline"], r["profile"]) == (loading, deadline, TYPICAL)
            and int(r["times_more_reliable"]) in factors
        ]
        line_style(axes, factors, needed, index, label)
        axes.lines[-1].set_markevery(1)
    axes.axhline(1, color=CLASSICAL, linewidth=2)
    axes.axhspan(1e-3, 1, color=CLASSICAL, alpha=0.1, linewidth=0)
    axes.text(10**6, 1.4, "faster hardware needed above this line", ha="right", color=CLASSICAL)
    axes.set(
        xscale="log",
        yscale="log",
        ylim=(5e-3, 1e7),
        xlabel="Times rarer that errors become",
        ylabel="Times faster that every operation must be",
    )
    axes.set_xticks(factors, [f"{factor:,}" for factor in factors])
    axes.set_yticks([0.01, 1, 100, 10**4, 10**6], ["1/100", "1", "100", "10,000", "1 million"])
    axes.minorticks_off()
    axes.grid(alpha=0.25)
    axes.spines[["top", "right"]].set_visible(False)
    axes.set_title("What WHERE needs to break even, starting from fast gates, 1 error in 10,000")
    figure.legend(loc="outside lower center", ncols=2, frameon=False)
    figure.savefig(SENSITIVITY_CHART, dpi=150)


if __name__ == "__main__":
    results = build()
    for path, records in results.items():
        write(path, records)
    draw_curves(results[CURVES])
    draw_gap(results[TABLE])
    draw_sensitivity(results[SENSITIVITY])
