"""Compare quantum with sampling and counting for a KPI, at every table size and precision.

Ordinary times come from the committed DuckDB timings. Quantum times are whole runs of the COUNT
circuit, sized in the same way as in ``scripts/count_estimation.py``. Precision is always absolute:
a target of 0.01 on a rate of 12% means 11% to 13%. All random choices use fixed seeds.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
from break_even import evenly_spread, rounded, swap_cost, time_steps
from count_estimation import whole_run
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from qdk import Context
from where_search import ESTIMATE_BOUND, ROOT, VALUE_BITS, filter_cost, write

from reality_checks.data_warehouse.break_even import time_at
from reality_checks.data_warehouse.classical import TRILLION, Timing, fit_speed
from reality_checks.data_warehouse.count import estimate_count, expected_sample_size, sample_size
from reality_checks.kpi_sampling.estimation import ALPHA, Work, exact_chances, measure_work
from reality_checks.kpi_sampling.sampling import (
    BLOCK_ROWS,
    RATE,
    SEGMENTS,
    KpiTable,
    allocate,
    block_sample,
    dated_table,
    row_sample,
    rows_saved,
    segmented_table,
    shuffled,
    stratified_sample,
)
from reality_checks.kpi_sampling.winner import (
    COUNT,
    QUANTUM,
    SAMPLE,
    Ordinary,
    SamplingSpeed,
    fit_sampling,
    quantum_wins,
)
from reality_checks.shared.charts import CLASSICAL
from reality_checks.shared.resource_estimates import (
    ESTIMATOR_API,
    PROFILES,
    QDK_VERSION,
    Estimate,
    HardwareProfile,
    LogicalCost,
    estimate,
    fit_costs,
    fit_swap_costs,
)

RESULTS = ROOT / "experiments/kpi-sampling/results"
SAMPLES = RESULTS / "sample-sizes.csv"
DESIGNS = RESULTS / "sampling-designs.csv"
SPEEDS = RESULTS / "sampling-speeds.csv"
SMALL = RESULTS / "quantum-small-tables.csv"
WORK = RESULTS / "quantum-work.csv"
TIMES = RESULTS / "quantum-times.csv"
WINNERS = RESULTS / "winners.csv"
FINER = RESULTS / "finer-targets.csv"
WIDTHS = RESULTS / "column-width.csv"
CHART = RESULTS / "winners.png"

SEED = 11
PRECISIONS = (0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001, 0.0005, 0.0002, 0.0001)
#: Far finer than any KPI. Only used to see how far off a quantum win is.
FINER_PRECISIONS = (1e-5, 1e-6, 1e-7, 1e-8, 1e-9)

TABLE_ROWS = 2**20
RUNS = 1000
FINER_RUNS = 200
LARGEST_DRAWN = 200_000  # bigger samples use the binomial distribution, which is the same thing
QSHARP_RUNS = 3  # the real circuit is slow at ±0.01 points
SMALL_TABLES = ((8, 1), (16, 2))  # visits, and how many converted: both 12.5%
SMALL_PRECISIONS = (0.1, 0.05, 0.03)
SMALL_RUNS = 8
FAILED_SHOTS = 0.001  # the error correction lets the longest shot fail this often

SIZES = [2**bits for bits in range(10, 61, 2)]  # a thousand rows to a million trillion
FITTED_BITS = range(10, 15)  # tables with real reads that are counted directly
FITTED_SWAP_BITS = (3, 4, 5)
LOADINGS = ("row by row", "select-swap", "free")

TYPICAL = "qubit_gate_ns_e4/surface_code"
BEST = "qubit_maj_ns_e6/floquet_code"
CHEAP, MEASURED, DEAR = "cheap", "as measured", "dear"
#: Points between the sizes estimated, so that a crossing is not missed.
FINE_SIZES = [round(2 ** (bits / 4)) for bits in range(4 * 10, 4 * 60 + 1)]


# --- Ordinary samples -----------------------------------------------------------------------------


def observed(
    draw: Callable[[], float], truth: float, precision: float, runs: int = RUNS
) -> dict[str, Any]:
    """Repeat a sample and see how often it lands within the target, and its typical error."""
    errors = [abs(draw() - truth) for _ in range(runs)]
    return {
        "runs": runs,
        "runs_within_target": sum(error <= precision for error in errors),
        # 95% of normally distributed errors are within 1.96 standard deviations.
        "observed_precision": rounded(1.96 * math.sqrt(statistics.fmean(e * e for e in errors))),
    }


def sample_records() -> list[dict[str, Any]]:
    """The usual sample size at each target, tried out."""
    random = np.random.default_rng(SEED)
    table = segmented_table(TABLE_ROWS, SEGMENTS["similar groups"], random)
    records = []
    for precision in PRECISIONS:
        usual = expected_sample_size(precision, RATE, ALPHA)
        drawn = usual <= LARGEST_DRAWN
        truth = table.rate if drawn else RATE
        records.append(
            {
                "target_precision": precision,
                "usual_sample_rows": usual,
                "guaranteed_sample_rows": sample_size(precision, ALPHA),
                "simulated_by": "drawing rows" if drawn else "binomial distribution",
                "true_rate": rounded(truth),
                **observed(
                    partial(row_sample, table, usual, random)
                    if drawn
                    else partial(_binomial_share, usual, random),
                    truth,
                    precision,
                ),
            }
        )
    return records


def _binomial_share(rows: int, random: np.random.Generator) -> float:
    return int(random.binomial(rows, RATE)) / rows


def design_records(precision: float = 0.005) -> list[dict[str, Any]]:
    """Other ways to choose the same number of rows: by group, and in blocks."""
    random = np.random.default_rng(SEED)
    usual = expected_sample_size(precision, RATE, ALPHA)
    records = []

    def add(
        table: str, design: str, rows: int, saved: object, draw: Callable[[], float], truth: float
    ) -> None:
        records.append(
            {
                "table": table,
                "design": design,
                "target_precision": precision,
                "sample_rows": rows,
                "rows_saved_by_formula": saved,
                **observed(draw, truth, precision),
            }
        )

    for name, segments in SEGMENTS.items():
        table = segmented_table(TABLE_ROWS // 8, segments, random)
        add(
            name,
            "random rows",
            usual,
            "",
            partial(row_sample, table, usual, random),
            table.rate,
        )
        for design, best in (("split by size", False), ("best split", True)):
            split = allocate(segments, usual, best)
            add(
                name,
                design,
                sum(split),
                rounded(rows_saved(segments, best)),
                partial(stratified_sample, table, split, random),
                table.rate,
            )
    blocks = math.ceil(usual / BLOCK_ROWS)
    dated = dated_table(TABLE_ROWS, days=64, swing=0.06, random=random)
    orders: dict[str, KpiTable] = {
        "random order": shuffled(dated, random),
        "date order": dated,
    }
    for name, table in orders.items():
        draw = partial(block_sample, table, blocks, random)
        add(name, "blocks of rows", blocks * BLOCK_ROWS, "", draw, table.rate)
    return records


# --- Ordinary times -------------------------------------------------------------------------------


def named(query: str) -> list[Timing]:
    """One query's committed timings on evenly spread values."""
    return [timing for timing in evenly_spread() if timing.query == query]


def ordinary() -> dict[str, Ordinary]:
    """Three assumptions about what a sample costs, each with the same exact count.

    - *Cheap*: DuckDB's block sampler, assuming a bigger table costs nothing extra.
    - *As measured*: the same sampler, with the growth in its time that was measured.
    - *Dear*: DuckDB's row sampler, which reads the whole table to pick rows one by one.
    """
    count = fit_speed(named("count"))
    blocks = named("block sample, 100,000 rows"), named("block sample, 1,000,000 rows")
    single = named("row sample, 10,000 rows"), named("row sample, 100,000 rows")
    return {
        CHEAP: Ordinary(fit_sampling(*blocks, grows=False), count),
        MEASURED: Ordinary(fit_sampling(*blocks), count),
        DEAR: Ordinary(fit_sampling(*single), count),
    }


def speed_records() -> list[dict[str, Any]]:
    """What each assumption charges, in units that are easy to compare."""

    def nanoseconds(speed: SamplingSpeed) -> dict[str, Any]:
        return {
            "milliseconds_fixed": rounded(1e3 * speed.fixed),
            "nanoseconds_per_row_in_table": rounded(1e9 * speed.per_table_row),
            "nanoseconds_per_sampled_row": rounded(1e9 * speed.per_sampled_row),
            "smallest_sample_timed": speed.smallest,
        }

    rivals = ordinary()
    count = rivals[CHEAP].count
    return [
        *({"method": f"sample, {name}"} | nanoseconds(r.sampling) for name, r in rivals.items()),
        {"method": COUNT}
        | nanoseconds(SamplingSpeed(count.overhead_ms / 1000, 1 / count.rows_per_second, 0, 0))
        | {"nanoseconds_per_sampled_row": "", "smallest_sample_timed": ""},
    ]


# --- The quantum method ---------------------------------------------------------------------------


def small_records() -> list[dict[str, Any]]:
    """Run the whole circuit, table and all, on conversion columns of 8 and 16 visits."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    context.set_quantum_seed(SEED)
    random = Random(SEED)
    records = []
    for (rows, sales), precision in product(SMALL_TABLES, SMALL_PRECISIONS):
        found = []
        for _ in range(SMALL_RUNS):
            visits = [1] * sales + [0] * (rows - sales)
            random.shuffle(visits)
            found.append(estimate_count(context, visits, 0, precision, alpha=ALPHA))
        records.append(
            {
                "rows": rows,
                "conversions": sales,
                "target_precision": precision,
                "runs": SMALL_RUNS,
                "runs_containing_truth": sum(one.low <= sales <= one.high for one in found),
                "widest_half_range": rounded(max(one.high - one.low for one in found) / 2 / rows),
                "mean_filter_runs": rounded(sum(one.oracle_calls for one in found) / SMALL_RUNS),
                "mean_shots": rounded(sum(one.shots for one in found) / SMALL_RUNS),
                "qdk_version": QDK_VERSION,
                "simulator": "qdk.Context sparse state",
            }
        )
    return records


def measure_all(precisions: Sequence[float], runs: int = RUNS) -> dict[float, Work]:
    """The average work of a run at each target."""
    return {
        precision: measure_work(
            exact_chances(RATE, np.random.default_rng([SEED, index])), RATE, precision, runs
        )
        for index, precision in enumerate(precisions)
    }


def work_records(work: Mapping[float, Work]) -> list[dict[str, Any]]:
    """How the method behaves at each target: with exact chances, bad shots and the real circuit."""
    context = Context(project_root=str(ROOT / "quantum/shared"))
    context.set_quantum_seed(SEED)
    rotation = context.code.RealityChecks.Shared.CountGoodRotation
    circuit = partial(rotation, math.asin(math.sqrt(RATE)))
    records = []
    for index, (precision, found) in enumerate(work.items()):
        ruined = exact_chances(RATE, np.random.default_rng([SEED, 100 + index]), FAILED_SHOTS)
        worst = measure_work(ruined, RATE, precision, RUNS)
        real = measure_work(circuit, RATE, precision, QSHARP_RUNS)
        records.append(
            {
                "target_precision": precision,
                "runs": found.runs,
                "mean_filter_runs": found.grover_steps,
                "mean_shots": found.shots,
                "longest_shot_grover_steps": found.longest_shot_steps,
                "widest_half_range": rounded(found.widest),
                "runs_containing_truth": found.right,
                "runs_containing_truth_with_failed_shots": worst.right,
                "usual_sample_rows": expected_sample_size(precision, RATE, ALPHA),
                "qsharp_runs": real.runs,
                "qsharp_mean_filter_runs": real.grover_steps,
                "qsharp_runs_containing_truth": real.right,
                "qdk_version": QDK_VERSION,
            }
        )
    return records


def step_costs() -> dict[str, dict[int, LogicalCost]]:
    """One Grover step of COUNT at every table size, with each way of reading the table.

    Real reads are counted on small tables and extended by the growth formulas, which must fit
    exactly. Select-swap uses the block size that needs the fewest time steps. Free reads are
    counted at every size.
    """
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    by_row = fit_costs({2**b: filter_cost(context, b, False, True) for b in FITTED_BITS})
    by_swap = fit_swap_costs(
        {(2**b, k): swap_cost(context, b, k) for b in FITTED_BITS for k in FITTED_SWAP_BITS}
    )

    def quickest_swap(rows: int) -> LogicalCost:
        blocks = range(3, rows.bit_length())
        return min((by_swap.predict(rows, k) for k in blocks), key=time_steps)

    ways: tuple[Callable[[int], LogicalCost], ...] = (
        by_row.predict,
        quickest_swap,
        lambda rows: filter_cost(context, rows.bit_length() - 1, True, True),
    )
    return {
        name: {rows: way(rows) for rows in SIZES} for name, way in zip(LOADINGS, ways, strict=True)
    }


def width_records(bits: int = 12) -> list[dict[str, Any]]:
    """Count a step on a yes-or-no column too, which is quicker to read than the 32-bit one.

    The estimates use 32-bit values because the DuckDB timings do. This shows how much that costs.
    Every block size is counted directly, and the quickest is kept.
    """
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    code = context.code.RealityChecks.DataWarehouse
    random = Random(SEED)
    flags = [1] + [int(random.random() < RATE) for _ in range(2**bits - 1)]

    def steps(operation: object, *arguments: object) -> int:
        counts = context.logical_counts(operation, *arguments, False, True)
        return time_steps(LogicalCost.from_counts(counts))

    found = {
        ("select-swap", 1): min(
            steps(code.EstimateSwapFilter, flags, k, 1, 0) for k in range(bits - 1)
        ),
        ("select-swap", VALUE_BITS): min(
            time_steps(swap_cost(context, bits, k)) for k in range(bits - 3)
        ),
        ("free", 1): steps(code.EstimateFreeFilter, bits, 1, 0),
        ("free", VALUE_BITS): steps(code.EstimateFreeFilter, bits, VALUE_BITS, ESTIMATE_BOUND),
    }
    return [
        {
            "loading": loading,
            "rows": 2**bits,
            "value_bits": width,
            "time_steps_per_grover_step": count,
            "times_cheaper_than_32_bits": rounded(found[loading, VALUE_BITS] / count),
            "qdk_version": QDK_VERSION,
        }
        for (loading, width), count in found.items()
    ]


def whole_runs(
    work: Work, step: Mapping[int, LogicalCost], profile: HardwareProfile
) -> list[Estimate]:
    """One KPI estimate at every table size.

    The machine is sized for the longest shot, which may fail 1 time in 1,000. The time covers the
    filter runs of every shot, one after another.
    """
    found = []
    for rows in SIZES:
        longest = step[rows].repeated(work.longest_shot_steps)
        every = step[rows].repeated(work.grover_steps)
        found.append(whole_run(estimate(rows, longest, profile), longest, every))
    return found


# --- Who wins? ------------------------------------------------------------------------------------


def win_cells(prefix: str, quantum: Sequence[float], best: Sequence[float]) -> dict[str, Any]:
    """Where quantum is quicker. There is never more than one stretch of table sizes."""
    wins = quantum_wins(FINE_SIZES, quantum, best)
    if len(wins) > 1:
        raise ArithmeticError("Quantum wins, loses and wins again as the table grows.")
    first = wins[0].first if wins else None
    return {
        f"{prefix}wins_from_rows": rounded(first),
        f"{prefix}wins_to_rows": rounded(wins[0].last) if wins else "",
        f"{prefix}seconds_there": rounded(
            None if first is None else time_at(first, FINE_SIZES, quantum)
        ),
    }


def compare(
    precision: float, seconds: Sequence[float], sampling: str, rival: Ordinary
) -> dict[str, Any]:
    """One target, one kind of read and hardware, and one assumption about sampling."""
    usual = expected_sample_size(precision, RATE, ALPHA)
    guaranteed = sample_size(precision, ALPHA)
    quantum = [time_at(rows, SIZES, seconds) for rows in FINE_SIZES]
    best = [rival.best(rows, usual)[1] for rows in FINE_SIZES]
    behind = [q / c for q, c in zip(quantum, best, strict=True)]
    closest = min(range(len(behind)), key=behind.__getitem__)
    method, trillion = rival.best(TRILLION, usual)
    at_trillion = seconds[SIZES.index(TRILLION)]
    slow = [rival.slower().best(rows, usual)[1] for rows in FINE_SIZES]
    sure = [rival.best(rows, guaranteed)[1] for rows in FINE_SIZES]
    return {
        "sampling": sampling,
        "usual_sample_rows": usual,
        **win_cells("", quantum, best),
        **win_cells("slow_machine_", quantum, slow),
        **win_cells("guaranteed_sample_", quantum, sure),
        "quantum_seconds_at_2^40": rounded(at_trillion),
        "ordinary_method_at_2^40": method,
        "ordinary_seconds_at_2^40": rounded(trillion),
        "times_slower_at_2^40": rounded(at_trillion / trillion),
        "least_times_slower": rounded(behind[closest]),
        "least_times_slower_rows": rounded(FINE_SIZES[closest]),
    }


def build() -> dict[Path, list[dict[str, Any]]]:
    """Everything that goes in the results files."""
    steps = step_costs()
    work = measure_all(PRECISIONS)
    finer = measure_all(FINER_PRECISIONS, FINER_RUNS)
    rivals = ordinary()
    times: list[dict[str, Any]] = []
    winners: list[dict[str, Any]] = []
    further: list[dict[str, Any]] = []
    for precision, loading, profile in product((*work, *finer), LOADINGS, PROFILES):
        normal = precision in work
        if not normal and profile.name not in (TYPICAL, BEST):
            continue
        estimates = whole_runs((work if normal else finer)[precision], steps[loading], profile)
        seconds = [one.runtime_seconds for one in estimates]
        case = {"target_precision": precision, "loading": loading, "profile": profile.name}
        source = {"qdk_version": QDK_VERSION, "estimator_api": ESTIMATOR_API}
        (winners if normal else further).extend(
            case | compare(precision, seconds, name, rival) | source
            for name, rival in rivals.items()
        )
        if normal and profile.name in (TYPICAL, BEST):
            times += [
                case
                | {
                    "rows": one.rows,
                    "quantum_seconds": rounded(one.runtime_seconds),
                    "code_distance": one.code_distance,
                    "logical_qubits": one.logical_qubits,
                    "physical_qubits": one.physical_qubits,
                }
                | source
                for one in estimates
            ]
    return {
        SAMPLES: sample_records(),
        DESIGNS: design_records(),
        SPEEDS: speed_records(),
        SMALL: small_records(),
        WORK: work_records(work),
        TIMES: times,
        WINNERS: winners,
        FINER: further,
        WIDTHS: width_records(),
    }


# --- Chart ----------------------------------------------------------------------------------------

CHART_SIZES = [size for size in SIZES if size <= 2**56]
#: Dark, middling and light, so the three still differ in greyscale. Quantum is also hatched.
WINNER_COLOURS = {QUANTUM: "#b3400a", SAMPLE: "#86bdea", COUNT: "#ecebe6"}
WINNER_NAMES = {
    QUANTUM: "Quantum is quicker (fast gates, 1 error in 10,000)",
    SAMPLE: "An ordinary sample is quicker",
    COUNT: "Counting every row is quicker",
}
PANEL_ROWS = {"select-swap": "Real reads", "free": "Free reads"}
PANEL_COLUMNS = {
    CHEAP: "Cheap sampling: the same time\nhowever big the table",
    MEASURED: "Sampling as measured: slows\na little as the table grows",
    DEAR: "Dear sampling: reads the\nwhole table to pick rows",
}
ROW_TICKS = {
    2**10: "1 thousand",
    2**20: "1 million",
    2**30: "1 billion",
    2**40: "1 trillion",
    2**50: "1,000 trillion",
}


def winners_at(
    records: Sequence[Mapping[str, Any]], profile: str, loading: str, sampling: str
) -> list[list[str]]:
    """Who wins in each square of one panel: table sizes down, targets across."""
    rival = ordinary()[sampling]
    seconds = {
        (float(r["target_precision"]), int(r["rows"])): float(r["quantum_seconds"])
        for r in records
        if (r["profile"], r["loading"]) == (profile, loading)
    }
    return [
        [
            rival.winner(
                rows, expected_sample_size(precision, RATE, ALPHA), seconds[precision, rows]
            )
            for precision in PRECISIONS
        ]
        for rows in CHART_SIZES
    ]


def draw(records: Sequence[Mapping[str, Any]]) -> None:
    """One panel for each way of reading and each assumption about sampling."""
    order = list(WINNER_COLOURS)
    figure = Figure(figsize=(12, 9.2), layout="constrained")
    panels = figure.subplots(2, 3, sharex=True, sharey=True)
    edges_x = np.arange(len(PRECISIONS) + 1) - 0.5
    edges_y = np.arange(len(CHART_SIZES) + 1) - 0.5
    for (loading, sampling), axes in zip(
        product(PANEL_ROWS, PANEL_COLUMNS), panels.flat, strict=True
    ):
        typical = np.array(
            [
                [order.index(w) for w in line]
                for line in winners_at(records, TYPICAL, loading, sampling)
            ]
        )
        axes.pcolormesh(
            edges_x,
            edges_y,
            typical,
            cmap=ListedColormap(list(WINNER_COLOURS.values())),
            vmin=-0.5,
            vmax=2.5,
            edgecolors="white",
            linewidth=0.6,
        )
        for y, x in zip(*np.nonzero(typical == order.index(QUANTUM)), strict=True):
            axes.add_patch(_square(x, y, facecolor="none", edgecolor="white", hatch="///"))
        best = [
            [w == QUANTUM for w in line] for line in winners_at(records, BEST, loading, sampling)
        ]
        _outline(axes, best)
        if (typical != order.index(QUANTUM)).all():
            axes.text(
                4.5,
                len(CHART_SIZES) - 4,
                "No quantum win here",
                ha="center",
                bbox={"facecolor": "white", "edgecolor": CLASSICAL, "boxstyle": "round,pad=0.4"},
            )
        axes.axhline(CHART_SIZES.index(TRILLION), color=CLASSICAL, linewidth=1, linestyle=":")
        axes.set_xticks(range(len(PRECISIONS)), [f"{100 * p:g}" for p in PRECISIONS])
        axes.tick_params(axis="x", labelsize=8.5)
        axes.set_yticks([CHART_SIZES.index(rows) for rows in ROW_TICKS], list(ROW_TICKS.values()))
        axes.spines[:].set_visible(False)
        axes.tick_params(length=0)
        if loading == "select-swap":
            axes.set_title(PANEL_COLUMNS[sampling], fontsize=11)
        else:
            axes.set_xlabel("Target precision, ± percentage points")
        if sampling == CHEAP:
            axes.set_ylabel(f"{PANEL_ROWS[loading]}\nRows in table", fontsize=11)
    figure.suptitle("Who estimates a 12% conversion rate first?", fontsize=14)
    handles: list[Artist] = [
        _square(
            0,
            0,
            facecolor=colour,
            edgecolor="white",
            hatch="///" if name == QUANTUM else None,
            label=WINNER_NAMES[name],
        )
        for name, colour in WINNER_COLOURS.items()
    ]
    handles.append(
        Line2D(
            [],
            [],
            color="black",
            linewidth=2,
            label="Edge of the quantum area on the best hardware",
        )
    )
    figure.legend(handles=handles, loc="outside lower center", ncols=2, frameon=False)
    figure.savefig(CHART, dpi=150)


def _square(x: float, y: float, **style: object) -> Rectangle:
    return Rectangle((x - 0.5, y - 0.5), 1, 1, linewidth=0, **style)  # type: ignore[arg-type]


def _outline(axes: Axes, wins: Sequence[Sequence[bool]]) -> None:
    """Draw a line under the smallest table that quantum wins at each target."""
    heights = [
        next((y - 0.5 for y, line in enumerate(wins) if line[x]), math.nan)
        for x in range(len(wins[0]))
    ]
    axes.step(
        np.arange(len(heights) + 1) - 0.5,
        [*heights, heights[-1]],
        where="post",
        color="black",
        linewidth=2,
    )


if __name__ == "__main__":
    results = build()
    for path, records in results.items():
        write(path, records)
    draw(results[TIMES])
