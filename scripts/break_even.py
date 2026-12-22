"""Work out when quantum would beat DuckDB at WHERE, MIN and COUNT, and what would have to change.

Every quantum number is one whole run: Q# circuit counts for one step, times the steps in the run,
through the QDK's estimator. Every ordinary number is a committed DuckDB timing. The random tables
and the COUNT schedule use fixed seeds, so results repeat exactly.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import product
from pathlib import Path
from random import Random
from typing import Any, NamedTuple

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
    reliability_needed,
    rows_within,
    sample_or_count,
    speed_up_to_draw_level,
    speed_up_to_stay_ahead,
    time_at,
    unknown_match_steps,
)
from reality_checks.data_warehouse.classical import TRILLION, Timing, read_timings
from reality_checks.data_warehouse.minimum import step_budget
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
    fit_block_costs,
    fit_costs,
    fit_swap_costs,
    improved,
)

TIMINGS = RESULTS / "classical-timings.csv"
CURVES = RESULTS / "break-even-estimates.csv"
TABLE = RESULTS / "break-even.csv"
SENSITIVITY = RESULTS / "break-even-sensitivity.csv"
FAR = RESULTS / "break-even-extrapolated.csv"
CURVES_CHART = RESULTS / "break-even-curves.png"
TABLE_CHART = RESULTS / "break-even-gap.png"
SENSITIVITY_CHART = SENSITIVITY.with_suffix(".png")

FITTED_BITS = range(10, 15)  # tables with real reads that are counted directly
FITTED_SWAP_BITS = (3, 4, 5)
FITTED_BLOCK_BITS = (6, 7)
SIZES = [2**bits for bits in range(10, 61, 2)]  # a thousand rows to a million trillion
#: Far past any real table, to see whether lines that are closing on each other would ever meet.
FAR_SIZES = [2**bits for bits in range(62, 121, 2)]
ALL_SIZES = [*SIZES, *FAR_SIZES]
CURVE_SIZES = [size for size in SIZES if size <= TRILLION]
BLOCKS = "block search"
LOADINGS = ("row by row", "select-swap", BLOCKS, "free")

HOUR = 3600
DEADLINES = {"working day": 8 * HOUR, "week": 7 * 24 * HOUR, "month": 30 * 24 * HOUR}
#: The last is close to never. Only whole powers of ten are tried, because the estimator can take
#: minutes or more over T gates whose error rate is a few in a hundred.
MORE_RELIABLE = (1, 10, 100, 1000, 10**4, 10**6, 10**15)
#: Rounded so that results match on every operating system.
DIGITS = 5

# --- What one step costs --------------------------------------------------------------------------


class Filter(NamedTuple):
    """What a step has to mark. Only a search over blocks needs to know how many rows may match."""

    below: bool  # for MIN, whose filter is "less than"
    one_match: bool  # at most one row matches, so no block can hold two


ONE, ANY, BELOW = Filter(False, True), Filter(False, False), Filter(True, False)


class Read(NamedTuple):
    """One Grover step at one table size, with one way of reading."""

    step: LogicalCost
    places: int  # what the search chooses between: rows, or blocks of rows
    block_rows: int | None = None

    @property
    def depth(self) -> float:
        """How long a whole search takes, up to a constant: its steps grow as √places."""
        return time_steps(self.step) * math.sqrt(self.places)


#: Ways to do a step, by way of reading, filter and rows. The quickest is used on each hardware.
Reads = Mapping[str, Mapping[Filter, Mapping[int, Sequence[Read]]]]


def random_table(bits: int) -> list[int]:
    """2^bits random values. The first uses every bit, so the lookup cannot be simplified."""
    random = Random(bits)
    return [2**VALUE_BITS - 1] + [random.randrange(2**VALUE_BITS) for _ in range(2**bits - 1)]


def swap_cost(context: Context, bits: int, swap_bits: int, below: bool = False) -> LogicalCost:
    """Count one Grover step with a select-swap read of a table of 2^bits random 32-bit values."""
    operation = context.code.RealityChecks.DataWarehouse.EstimateSwapFilter
    return LogicalCost.from_counts(
        context.logical_counts(
            operation, random_table(bits), swap_bits, VALUE_BITS, ESTIMATE_BOUND, below, True
        )
    )


def block_cost(context: Context, bits: int, block_bits: int, marks: Filter) -> LogicalCost:
    """Count one Grover step that filters a whole block of 2^block_bits rows at once."""
    operation = context.code.RealityChecks.DataWarehouse.EstimateBlockFilter
    table = random_table(bits)
    return LogicalCost.from_counts(
        context.logical_counts(
            operation, table, block_bits, VALUE_BITS, ESTIMATE_BOUND, marks.below, marks.one_match
        )
    )


def time_steps(cost: LogicalCost) -> int:
    """The estimator's logical depth: three steps for each CCZ and one for each measurement."""
    return 3 * cost.ccz_gates + cost.measurements


def read_by_row(context: Context, marks: Filter) -> dict[int, list[Read]]:
    """The QDK's standard read, by fitted growth."""
    model = fit_costs(
        {2**b: filter_cost(context, b, False, True, marks.below) for b in FITTED_BITS}
    )
    return {rows: [Read(model.predict(rows), rows)] for rows in ALL_SIZES}


def read_by_swap(context: Context, marks: Filter) -> dict[int, list[Read]]:
    """The select-swap read with its quickest block size, by fitted growth."""
    model = fit_swap_costs(
        {
            (2**b, k): swap_cost(context, b, k, marks.below)
            for b, k in product(FITTED_BITS, FITTED_SWAP_BITS)
        }
    )
    return {
        rows: [
            min(
                (Read(model.predict(rows, k), rows, 2**k) for k in range(3, rows.bit_length())),
                key=lambda read: (read.depth, read.step.qubits),
            )
        ]
        for rows in ALL_SIZES
    }


def read_blocks(context: Context, marks: Filter) -> dict[int, list[Read]]:
    """A search over blocks. The best block size, and half that, which needs half the qubits.

    The smaller one can be quicker, if it needs lighter error correction. Tables no bigger than
    those in the fit are counted directly.
    """
    model = fit_block_costs(
        {
            (2**b, k): block_cost(context, b, k, marks)
            for b, k in product(FITTED_BITS, FITTED_BLOCK_BITS)
        },
        VALUE_BITS,
    )
    found = {}
    for rows in ALL_SIZES:
        bits = rows.bit_length() - 1
        options = {
            k: Read(model.predict(rows, k), rows >> k, 2**k) for k in range(1, bits - 1)
        }  # at least four blocks
        best = min(options, key=lambda k: (options[k].depth, k))
        chosen = [k for k in (best - 1, best) if k in options]
        found[rows] = [
            Read(block_cost(context, bits, k, marks), rows >> k, 2**k)
            if bits <= max(FITTED_BITS)
            else options[k]
            for k in chosen
        ]
    return found


def read_free(context: Context, marks: Filter) -> dict[int, list[Read]]:
    """Free reads, counted directly at every size."""
    return {
        rows: [Read(filter_cost(context, rows.bit_length() - 1, True, True, marks.below), rows)]
        for rows in ALL_SIZES
    }


def reads(context: Context) -> Reads:
    """Cost each way of reading at every size, for each filter."""
    found: dict[str, dict[Filter, dict[int, list[Read]]]] = {}
    for loading, cost in (
        ("row by row", read_by_row),
        ("select-swap", read_by_swap),
        ("free", read_free),
    ):
        above = cost(context, ANY)
        found[loading] = {ONE: above, ANY: above, BELOW: cost(context, BELOW)}
    found[BLOCKS] = {marks: read_blocks(context, marks) for marks in (ONE, ANY, BELOW)}
    return found


# --- Whole runs -----------------------------------------------------------------------------------


BEST_CASE = "WHERE, 1 match, number known"
REALISTIC = "WHERE, 1 match, number unknown"
NO_MATCH = "WHERE, no match"

_estimated = cache(estimate)


def estimated(rows: int, cost: LogicalCost, profile: HardwareProfile) -> Estimate:
    """Reuse estimates on published hardware, which the table and the sensitivity share."""
    return estimate(rows, cost, profile) if profile.changes else _estimated(rows, cost, profile)


@dataclass(frozen=True)
class Run:
    """The Grover steps in one run of a query, which may be split over many separate circuits.

    The steps depend on the number of places searched, which are rows or blocks of rows.
    """

    steps: Callable[[int], int]
    #: The most steps in any one circuit.
    longest_circuit: Callable[[int], int]
    marks: Filter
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
        run = read.step.repeated(self.steps(read.places))
        if not (self.sized_per_circuit if per_circuit is None else per_circuit):
            return estimated(rows, run, profile)
        circuit = read.step.repeated(self.longest_circuit(read.places))
        return whole_run(estimated(rows, circuit, profile), circuit, run)

    def quickest(
        self, rows: int, options: Sequence[Read], profile: HardwareProfile
    ) -> tuple[Estimate, Read]:
        """The quickest of several ways to do the same run, or the smallest machine if level."""
        tried = [(self.estimate(rows, read, profile), read) for read in options]
        return min(tried, key=lambda pair: (pair[0].runtime_seconds, pair[0].physical_qubits))

    def cost_of_strictness(self, rows: int, read: Read, profile: HardwareProfile) -> float:
        """How many times longer a run takes if nothing in it may fail, not just no one circuit."""
        strict, loose = (self.estimate(rows, read, profile, rule) for rule in (False, True))
        return strict.runtime_seconds / loose.runtime_seconds


@cache
def runs() -> dict[str, Run]:
    """One complete run of each query."""

    def counting(precision: float) -> Run:
        work = measure_work(precision)
        return Run(
            lambda places: work.grover_steps,
            lambda places: work.longest_shot_steps,
            ANY,
            sized_per_circuit=True,
        )

    def one_search(places: int) -> int:
        """The limit on the steps in one attempt of a search that does not know the matches."""
        return math.ceil(math.sqrt(places))

    return {
        BEST_CASE: Run(known_match_steps, known_match_steps, ONE),
        REALISTIC: Run(lambda places: unknown_match_steps(places, 1), one_search, ANY),
        NO_MATCH: Run(lambda places: unknown_match_steps(places, 0), one_search, ANY),
        "MIN": Run(step_budget, one_search, BELOW),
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
    reads: Sequence[Read]
    #: See ``Run.cost_of_strictness``. At 2^40 rows.
    strictness: float

    @property
    def seconds(self) -> list[float]:
        return [one.runtime_seconds for one in self.estimates]


def curve(
    work: Reads, query: str, loading: str, profile: HardwareProfile, sizes: Sequence[int]
) -> Curve:
    """Estimate one query's whole runs, accepting 1 failure in 1,000."""
    run = runs()[query]
    options = work[loading][run.marks]
    chosen = [run.quickest(rows, options[rows], profile) for rows in sizes]
    trillion = run.quickest(TRILLION, options[TRILLION], profile)[1]
    return Curve(
        query,
        loading,
        profile,
        [one for one, _ in chosen],
        [read for _, read in chosen],
        run.cost_of_strictness(TRILLION, trillion, profile),
    )


def can_run(query: str, loading: str) -> bool:
    """COUNT cannot search over blocks: it needs the share of rows that match, not of blocks."""
    return loading != BLOCKS or "COUNT" not in query


def curves(work: Reads) -> list[Curve]:
    """Every query, way of reading and kind of hardware."""
    return [
        curve(work, query, loading, profile, SIZES)
        for query, loading, profile in product(runs(), LOADINGS, PROFILES)
        if can_run(query, loading)
    ]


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
            "block_rows": read.block_rows or "",
            "qdk_version": one.qdk_version,
            "estimator_api": one.estimator_api,
        }
        for curve in found
        for one, read in zip(curve.estimates, curve.reads, strict=True)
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


def table_records(found: Sequence[Curve], work: Reads) -> list[dict[str, Any]]:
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
        time_steps(work["free"][ONE][rows][0].step.repeated(known_match_steps(rows)))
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


def sensitivity_records(work: Reads) -> list[dict[str, Any]]:
    """What the best case for quantum needs, by deadline, read, hardware and error rate."""
    scan = classical()[BEST_CASE, "scan"]
    assert isinstance(scan, Scan)
    run = runs()[BEST_CASE]
    records = []
    for loading, profile in product(LOADINGS, PROFILES):
        options = work[loading][ONE]
        big = options[2**50][0]
        check_that_time_scales(loading, profile, big.step.repeated(run.steps(big.places)))
        times = {
            factor: [
                run.quickest(
                    rows,
                    options[rows],
                    improved(profile, more_reliable=factor) if factor > 1 else profile,
                )[0].runtime_seconds
                for rows in SIZES
            ]
            for factor in MORE_RELIABLE
        }
        for name, deadline in DEADLINES.items():
            lasting = {
                factor: speed_up_to_stay_ahead(deadline, scan.fast, SIZES, seconds)
                for factor, seconds in times.items()
            }
            for factor, seconds in times.items():
                level, level_rows = speed_up_to_draw_level(deadline, scan.fast, SIZES, seconds)
                records.append(
                    {
                        "query": BEST_CASE,
                        "loading": loading,
                        "profile": profile.name,
                        "deadline": name,
                        "deadline_seconds": deadline,
                        "largest_table_rows": rounded(rows_within(scan.fast, deadline)),
                        "times_more_reliable": factor,
                        "speed_up_to_draw_level": rounded(level),
                        "rows_where_level": rounded(level_rows),
                        "speed_up_to_stay_ahead": rounded(lasting[factor]),
                        "speed_up_to_stay_ahead_slow_runner": rounded(
                            speed_up_to_stay_ahead(deadline, scan.slow, SIZES, seconds)
                        ),
                        "reliability_enough_alone": reliability_needed(lasting) or "",
                        "growth_power": rounded(growth_power(SIZES[-11:], seconds[-11:])),
                        "qdk_version": QDK_VERSION,
                        "estimator_api": ESTIMATOR_API,
                    }
                )
    return records


# --- Would the lines ever meet? -------------------------------------------------------------------


def far_records(work: Reads) -> list[dict[str, Any]]:
    """Follow the block search past 2^60 rows until it meets DuckDB's line, if it does.

    This only extends formulas. No table is this big and no scan could run this long. It stops
    where the machine needs more physical qubits than the estimator can count, about 2^64.
    """
    records = []
    scans = classical()
    for query, profile in product((BEST_CASE, "MIN"), PROFILES):
        run, options, scan = runs()[query], work[BLOCKS][runs()[query].marks], scans[query, "scan"]
        line: list[Estimate] = []
        for rows in ALL_SIZES:
            try:
                line.append(run.quickest(rows, options[rows], profile)[0])
            except OverflowError:
                break
            if rows > SIZES[-1] and line[-1].runtime_seconds < scan.fast.seconds(rows):
                break
        sizes = ALL_SIZES[: len(line)]
        seconds = [one.runtime_seconds for one in line]
        qubits = [float(one.physical_qubits) for one in line]
        for machine, speed in (("fast", scan.fast), ("slow", scan.slow)):
            meet = break_even(sizes, seconds, [speed.seconds(rows) for rows in sizes])
            records.append(
                {
                    "query": query,
                    "loading": BLOCKS,
                    "profile": profile.name,
                    "duckdb_machine": machine,
                    "extrapolated_break_even_rows": rounded(meet),
                    "seconds": rounded(meet and time_at(meet, sizes, seconds)),
                    "physical_qubits": rounded(meet and time_at(meet, sizes, qubits)),
                    "times_slower_at_2^60": rounded(
                        seconds[len(SIZES) - 1] / speed.seconds(SIZES[-1])
                    ),
                    "largest_rows_checked": sizes[-1],
                    "qdk_version": QDK_VERSION,
                    "estimator_api": ESTIMATOR_API,
                }
            )
    return records


def build() -> dict[Path, list[dict[str, Any]]]:
    """Everything that goes in the four results files."""
    work = reads(Context(project_root=str(ROOT / "quantum/data-warehouse")))
    found = curves(work)
    return {
        CURVES: curve_records(found),
        TABLE: table_records(found, work),
        SENSITIVITY: sensitivity_records(work),
        FAR: far_records(work),
    }


# --- Charts ---------------------------------------------------------------------------------------

SHOWN = (
    "qubit_gate_us_e4/surface_code",
    "qubit_gate_ns_e3/surface_code",
    "qubit_gate_ns_e4/surface_code",
    "qubit_maj_ns_e6/floquet_code",
)
TYPICAL = "qubit_gate_ns_e4/surface_code"
NAMES = {
    "free": "If reading the table were free",
    BLOCKS: "Real reads, block search",
    "select-swap": "Real reads, select-swap",
    "row by row": "Real reads, row by row",
}
PANELS = ("free", BLOCKS, "select-swap")


def draw_curves(records: Sequence[Mapping[str, Any]]) -> None:
    """The best case for WHERE against DuckDB, one panel for each way of reading the table."""
    labels = {profile.name: profile.label for profile in PROFILES}
    scan = classical()[BEST_CASE, "scan"]
    figure = Figure(figsize=(12, 5.4), layout="constrained")
    figure.get_layout_engine().set(wspace=0.08)  # type: ignore[union-attr, call-arg]
    panels = figure.subplots(1, 3, sharey=True)
    for axes, loading in zip(panels, PANELS, strict=True):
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
        axes.set_title(NAMES[loading])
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
    for index, loading in enumerate(NAMES):
        found = {
            (r["query"], r["ordinary_method"]): float(r[gap])
            for r in rows
            if r["loading"] == loading
        }
        axes.plot(
            [found[name] for name in names if name in found],
            [place for place, name in enumerate(names) if name in found],
            linestyle="none",
            marker=MARKERS[index],
            color=COLOURS[index],
            markeredgecolor=CLASSICAL,
            markersize=9,
            label=NAMES[loading],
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
    figure.legend(loc="outside lower center", ncols=2, frameon=False)
    figure.savefig(TABLE_CHART, dpi=150)


POWERS = {-3: "1/1,000", 0: "1", 3: "1,000", 6: "1 million", 9: "1 billion", 12: "1 trillion"}


def draw_sensitivity(records: Sequence[Mapping[str, Any]]) -> None:
    """The speed-up needed to break even in time as errors get rarer, for real and free reads."""
    figure = Figure(figsize=(9, 5), layout="constrained")
    axes = figure.subplots()
    factors = [factor for factor in MORE_RELIABLE if factor <= 10**6]
    lines = (
        (BLOCKS, "working day", "Real reads (block search), within a working day"),
        (BLOCKS, "week", "Real reads (block search), within a week"),
        (BLOCKS, "month", "Real reads (block search), within a month"),
        ("free", "working day", "Free reads, within a working day"),
    )
    for index, (loading, deadline, label) in enumerate(lines):
        needed = [
            float(r["speed_up_to_stay_ahead"])
            for r in records
            if (r["loading"], r["deadline"], r["profile"]) == (loading, deadline, TYPICAL)
            and int(r["times_more_reliable"]) in factors
        ]
        line_style(axes, factors, needed, index, label)
        axes.lines[-1].set_markevery(1)
    axes.axhline(1, color=CLASSICAL, linewidth=2)
    axes.axhspan(1e-2, 1, color=CLASSICAL, alpha=0.1, linewidth=0)
    axes.text(10**6, 1.4, "faster hardware needed above this line", ha="right", color=CLASSICAL)
    axes.set(
        xscale="log",
        yscale="log",
        ylim=(0.05, 3000),
        xlabel="Times rarer that errors become",
        ylabel="Times faster that every operation must be",
    )
    axes.set_xticks(factors, [f"{factor:,}" for factor in factors])
    axes.set_yticks([0.1, 1, 10, 100, 1000], ["1/10", "1", "10", "100", "1,000"])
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
