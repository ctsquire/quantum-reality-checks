"""Check the sample sizes, the quantum ranges and who wins, then rebuild every results file."""

from __future__ import annotations

import csv
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from qdk import Context

from reality_checks.data_warehouse.classical import Speed, Timing
from reality_checks.data_warehouse.count import expected_sample_size
from reality_checks.kpi_sampling.estimation import exact_chances, measure_work
from reality_checks.kpi_sampling.sampling import (
    BLOCK_ROWS,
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
    Win,
    fit_sampling,
    quantum_wins,
)
from reality_checks.shared.resource_estimates import PROFILES, LogicalCost, estimate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from kpi_sampling import (
    BEST,
    BLOCK_IDEA,
    CHART_SIZES,
    CHEAP,
    DEAR,
    DESIGNS,
    FINER,
    MEASURED,
    PRECISIONS,
    SAMPLES,
    SIDE_BY_SIDE,
    SIZES,
    SMALL,
    SPEEDS,
    TIMES,
    TYPICAL,
    WIDTHS,
    WINNERS,
    WORK,
    Unit,
    build,
    ordinary,
    step_costs,
    swap_filter_cost,
    whole_runs,
    winners_at,
)
from where_search import ROOT, filter_cost

Row = dict[str, str]


@pytest.fixture(scope="module")
def results() -> dict[Path, list[dict[str, Any]]]:
    return build()


@pytest.fixture
def random() -> np.random.Generator:
    return np.random.default_rng(3)


def committed(path: Path) -> list[Row]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


# --- Ordinary samples -----------------------------------------------------------------------------


@pytest.mark.parametrize("precision", [0.05, 0.01, 0.005])
def test_the_usual_sample_size_gives_the_precision_it_promises(
    random: np.random.Generator, precision: float
) -> None:
    """Draw real samples. About 95% must land within the target, and clearly fewer with half."""
    table = segmented_table(2**17, SEGMENTS["similar groups"], random)
    assert table.rate == pytest.approx(0.12, abs=1e-4)
    usual = expected_sample_size(precision, 0.12)
    assert usual == math.ceil(0.12 * 0.88 * (1.959964 / precision) ** 2)
    within = {
        rows: sum(
            abs(row_sample(table, rows, random) - table.rate) <= precision for _ in range(1000)
        )
        for rows in (usual, usual // 2)
    }
    print(f"±{precision}: {within}")
    assert 925 <= within[usual] <= 975
    assert within[usual // 2] < 880


def test_every_simulated_target_matches_the_formula() -> None:
    """Over 1,000 samples at each target, from ±10 to ±0.01 points."""
    rows = committed(SAMPLES)
    assert [float(row["target_precision"]) for row in rows] == list(PRECISIONS)
    for row in rows:
        assert 925 <= int(row["runs_within_target"]) <= 975
        assert float(row["observed_precision"]) == pytest.approx(
            float(row["target_precision"]), rel=0.07
        )


@pytest.mark.parametrize("name", SEGMENTS)
def test_splitting_into_groups_saves_what_the_formula_says(
    random: np.random.Generator, name: str
) -> None:
    segments = SEGMENTS[name]
    table = segmented_table(2**14, segments, random)
    assert sum(part.share * part.rate for part in segments) == pytest.approx(0.12)
    sample = 1000
    for best in (False, True):
        split = allocate(segments, sample, best)
        assert abs(sum(split) - sample) <= 1
        errors = [stratified_sample(table, split, random) - table.rate for _ in range(2000)]
        variance = float(np.mean(np.square(errors)))
        expected = 0.12 * 0.88 / sample * (1 - rows_saved(segments, best))
        assert variance == pytest.approx(expected, rel=0.12)
    assert rows_saved(segments, True) >= rows_saved(segments, False) >= 0


def test_blocks_only_work_on_rows_in_random_order(random: np.random.Generator) -> None:
    dated = dated_table(2**20, days=64, swing=0.06, random=random)
    mixed = shuffled(dated, random)
    assert mixed.rate == dated.rate

    def error(table: KpiTable) -> float:
        errors = [block_sample(table, 8, random) - table.rate for _ in range(1000)]
        return math.sqrt(float(np.mean(np.square(errors))))

    assert error(mixed) == pytest.approx(math.sqrt(0.12 * 0.88 / (8 * BLOCK_ROWS)), rel=0.15)
    assert error(dated) > 4 * error(mixed)
    with pytest.raises(ValueError, match="at least one block"):
        block_sample(mixed, 0, random)


# --- Quantum estimates ----------------------------------------------------------------------------


def test_small_quantum_runs_meet_their_ranges(results: dict[Path, list[dict[str, Any]]]) -> None:
    """The whole circuit, table and all: every range is narrow enough and nearly all are right."""
    rows = results[SMALL]
    right, runs = (sum(int(row[key]) for row in rows) for key in ("runs_containing_truth", "runs"))
    print(f"{right} of {runs} ranges from the full circuit held the true rate")
    # If ranges were right exactly 95% of the time, 42 or fewer out of 48 would be a 1% event.
    assert runs == 48
    assert right >= 43
    assert all(float(row["widest_half_range"]) <= row["target_precision"] for row in rows)


def test_the_method_holds_up_at_every_target(results: dict[Path, list[dict[str, Any]]]) -> None:
    """From ±10 to ±0.01 points: narrow enough, right, and still right when some shots fail."""
    rows = results[WORK]
    for row in rows:
        assert row["widest_half_range"] <= row["target_precision"]
        assert row["runs_containing_truth"] >= 0.95 * row["runs"]
        assert row["runs_containing_truth_with_failed_shots"] >= 0.95 * row["runs"]
    # The Q# circuit agrees with the exact chances. Three runs vary, so this is a loose check.
    assert sum(row["qsharp_runs_containing_truth"] for row in rows) >= 28
    for row in rows:
        assert row["qsharp_mean_filter_runs"] == pytest.approx(row["mean_filter_runs"], rel=0.35)
    finest = rows[-1]
    assert finest["target_precision"] == 0.0001
    assert finest["longest_shot_grover_steps"] > 3000
    # Ten times finer costs about ten times as many filter runs, against 100 times the rows.
    at_a_tenth = next(row for row in rows if row["target_precision"] == 0.001)
    growth = finest["mean_filter_runs"] / at_a_tenth["mean_filter_runs"]
    print(f"±0.1 to ±0.01 points: {growth:.1f} times the filter runs")
    assert 8 < growth < 14


def test_exact_chances_follow_the_circuit(random: np.random.Generator) -> None:
    count = exact_chances(0.12, random)
    angle = math.asin(math.sqrt(0.12))
    for power in (0, 1, 7, 3000):
        expected = math.sin((2 * power + 1) * angle) ** 2
        assert count(power, 10**6) / 10**6 == pytest.approx(expected, abs=0.003)
    # A run of ruined shots says yes every time.
    assert exact_chances(0.12, random, 0.999999)(0, 1000) >= 990
    with pytest.raises(ValueError, match="between 0 and 1"):
        exact_chances(1.0, random)
    work = measure_work(exact_chances(0.12, random), 0.12, 0.05, 50)
    assert work.runs == 50
    assert work.grover_steps < 200
    assert work.widest <= 0.05


def test_step_costs_match_a_larger_table_counted_directly() -> None:
    """16 times the fitted tables' smallest, and four times their biggest."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    steps = step_costs()
    whole = (True, False)  # a whole step, and only its filter
    assert steps["row by row"][2**16] == tuple(filter_cost(context, 16, False, w) for w in whole)
    direct = [tuple(swap_filter_cost(context, 16, k, w) for w in whole) for k in (4, 5, 6)]
    assert steps["select-swap"][2**16] in direct
    assert steps["free"][2**12] == tuple(filter_cost(context, 12, True, w) for w in whole)


def test_work_counts_every_batch() -> None:
    """100 shots with no steps, then batches with more, as the method asks for them."""
    work = measure_work(exact_chances(0.12, np.random.default_rng(1)), 0.12, 0.05, 40)
    assert work.largest_batch == 100
    assert 1 < work.batches < work.shots / 50
    # Side by side, a batch takes one shot's steps, so far fewer pass in a row.
    assert 0 < work.steps_in_a_row < work.grover_steps / 20


# A fast-gate cycle at distance d takes (4 × 50 + 2 × 100) × d nanoseconds.
CYCLE = 400e-9


def test_error_correction_is_sized_for_the_longest_shot() -> None:
    """The time covers every filter run, at the strength the longest single shot needs."""
    work = measure_work(exact_chances(0.12, np.random.default_rng(1)), 0.12, 0.01, 20)
    step = LogicalCost(100, ccz_gates=1000, measurements=1000)
    check = LogicalCost(100, ccz_gates=400, measurements=400)
    profile = next(p for p in PROFILES if p.name == TYPICAL)
    run = whole_runs(work, dict.fromkeys(SIZES, Unit(step, check)), profile)
    for one, shot, everything in (
        (run.unchecked[0], work.longest_shot_steps * 1000, work.grover_steps * 1000),
        (
            run.checked[0],
            work.longest_shot_steps * 1000 + 400,
            work.grover_steps * 1000 + work.shots * 400,
        ),
    ):
        for_shot, for_all = (
            estimate(SIZES[0], LogicalCost(100, ccz_gates=n, measurements=n), profile)
            for n in (shot, everything)
        )
        # Protecting the whole run would need stronger error correction, so the two are told apart.
        assert for_shot.code_distance < for_all.code_distance
        assert one.code_distance == for_shot.code_distance
        assert one.physical_qubits == for_shot.physical_qubits
        assert one.t_count == 4 * everything
        assert one.runtime_seconds == pytest.approx(
            4 * everything * CYCLE * one.code_distance, rel=0.01
        )


def test_shots_side_by_side_take_less_time_and_more_machines() -> None:
    work = measure_work(exact_chances(0.12, np.random.default_rng(1)), 0.12, 0.01, 20)
    step = LogicalCost(100, ccz_gates=1000, measurements=1000)
    units = dict.fromkeys(SIZES, Unit(step, LogicalCost(100, ccz_gates=400, measurements=400)))
    profile = next(p for p in PROFILES if p.name == TYPICAL)
    turns, at_once = (whole_runs(work, units, profile, together) for together in (False, True))
    for before, after, units_in_a_row in (
        (turns.unchecked[0], at_once.unchecked[0], 1000 * work.steps_in_a_row),
        (
            turns.checked[0],
            at_once.checked[0],
            1000 * work.steps_in_a_row + 400 * work.batches,
        ),
    ):
        assert after.physical_qubits == 100 * before.physical_qubits
        assert after.runtime_seconds == pytest.approx(
            4 * units_in_a_row * CYCLE * before.code_distance, rel=0.01
        )


def test_measured_rows_cost_as_much_as_sampled_ones() -> None:
    """Or one more filter run in each shot, if that is quicker."""
    work = measure_work(exact_chances(0.12, np.random.default_rng(1)), 0.12, 0.1, 20)
    step = LogicalCost(100, ccz_gates=1000, measurements=1000)
    profile = next(p for p in PROFILES if p.name == TYPICAL)
    run = whole_runs(work, dict.fromkeys(SIZES, Unit(step, step)), profile)
    before, checked = run.unchecked[0].runtime_seconds, run.checked[0].runtime_seconds
    assert before < checked < 100
    assert work.shots > 100
    for price in (0.0, 1e-3, 100.0):
        rival = Ordinary(SamplingSpeed(price, 0, 0, 1000), Speed("count", 1e9, 1e-9))
        assert run.seconds(2**20, rival) == pytest.approx(min(before + price, checked))
    # So a sample no bigger than the rows measured can only lose to a run that checks itself.
    assert run.seconds(2**20, Ordinary(SamplingSpeed(0.001, 0, 0, 1000), rival.count)) > 0.001


# --- Who wins, on made-up curves ------------------------------------------------------------------

STEADY = SamplingSpeed(fixed=1.0, per_table_row=0.0, per_sampled_row=0.01, smallest=100)
MADE_UP = Ordinary(STEADY, Speed("count", 0.0, 100.0))  # counts 100 rows a second


def test_a_sample_is_charged_for_its_rows_and_never_beats_a_small_table() -> None:
    assert STEADY.seconds(10**6, 50) == 1
    assert STEADY.seconds(10**6, 200) == 2
    assert MADE_UP.best(1000, 200) == (SAMPLE, 2)
    assert MADE_UP.best(150, 100) == (SAMPLE, 1)
    assert MADE_UP.best(90, 50) == (COUNT, 0.9)
    # As big as the table, so it is a count however quick sampling might look.
    assert MADE_UP.best(1000, 1000) == (COUNT, 10)
    slow = MADE_UP.slower()
    assert slow.best(1000, 200)[1] == pytest.approx(3.4)
    assert slow.best(90, 50)[1] == pytest.approx(1.53)


def test_the_winner_is_the_quickest_of_the_three() -> None:
    assert MADE_UP.winner(1000, 200, 1.9) == QUANTUM
    assert MADE_UP.winner(1000, 200, 2.0) == SAMPLE  # a tie
    assert MADE_UP.winner(1000, 200, 2.1) == SAMPLE
    assert MADE_UP.winner(90, 50, 5) == COUNT


@pytest.mark.parametrize(
    ("quantum", "ordinary_times", "expected"),
    [
        ([2, 2, 2], [1, 1, 1], []),
        ([1, 1, 1], [1, 1, 1], []),
        ([1, 1, 1], [2, 2, 2], [Win(10, None)]),
        ([10, 10, 10], [1, 100, 1000], [Win(math.sqrt(1000), None)]),
        ([10, 10, 10], [1, 100, 1], [Win(math.sqrt(1000), math.sqrt(1e5))]),
        ([1, 100, 1], [10, 10, 10], [Win(10, math.sqrt(1000)), Win(math.sqrt(1e5), None)]),
    ],
    ids=["never", "tie", "always", "from a size", "in the middle", "twice"],
)
def test_quantum_wins_finds_every_stretch(
    quantum: list[float], ordinary_times: list[float], expected: list[Win]
) -> None:
    found = quantum_wins([10, 100, 1000], quantum, ordinary_times)
    assert [win.first for win in found] == pytest.approx([win.first for win in expected])
    assert [win.last is None for win in found] == [win.last is None for win in expected]
    for win, wanted in zip(found, expected, strict=True):
        assert win.last == pytest.approx(wanted.last)
    with pytest.raises(ValueError, match="one quantum and one ordinary"):
        quantum_wins([10], quantum, ordinary_times)


def test_sampling_speed_comes_from_the_timings() -> None:
    def timing(rows: int, sample: int, milliseconds: float) -> Timing:
        return Timing(rows, "uniform", str(sample), 1, milliseconds, 0, 0, sample)

    small = [timing(1000, 10, 2), timing(2000, 10, 3)]
    large = [timing(2000, 110, 4)]
    growing = fit_sampling(small, large)
    assert growing.seconds(2000, 10) == pytest.approx(0.003)
    assert growing.seconds(3000, 10) == pytest.approx(0.004)
    assert growing.seconds(2000, 210) == pytest.approx(0.005)
    assert fit_sampling(small, large, grows=False).seconds(10**9, 10) == pytest.approx(0.003)
    with pytest.raises(ValueError, match="smaller sample"):
        fit_sampling(large, large)


def test_the_real_speeds_agree_with_the_timings_they_came_from() -> None:
    """Middle times on 100 million rows, in the committed DuckDB file."""
    rivals = ordinary()
    rows = 10**8
    assert rivals[CHEAP].sampling.seconds(rows, 976_425) == pytest.approx(1.6745e-3)
    assert rivals[MEASURED].sampling.seconds(rows, 98_386) == pytest.approx(1.055e-3)
    assert rivals[DEAR].sampling.seconds(rows, 100_000) == pytest.approx(175.7164e-3)
    assert rivals[DEAR].best(rows, 100_000)[0] == COUNT


# --- Results --------------------------------------------------------------------------------------

FILES = [
    *(SAMPLES, DESIGNS, SPEEDS, SMALL, WORK, TIMES),
    *(WINNERS, FINER, SIDE_BY_SIDE, BLOCK_IDEA, WIDTHS),
]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_results_reproduce_the_committed_csv(
    results: dict[Path, list[dict[str, Any]]], path: Path
) -> None:
    rebuilt = [{key: str(value) for key, value in row.items()} for row in results[path]]
    print(f"{path.name}: {len(rebuilt)} rows rebuilt")
    assert rebuilt == committed(path)


def test_the_chart_squares_agree_with_the_winning_sizes() -> None:
    """The chart is drawn from the times, and the table of winning sizes is worked out apart."""
    times, table = committed(TIMES), committed(WINNERS)
    for row in table:
        if row["profile"] not in (TYPICAL, BEST) or row["loading"] == "row by row":
            continue
        squares = winners_at(times, row["profile"], row["loading"], row["sampling"])
        column = PRECISIONS.index(float(row["target_precision"]))
        first = float(row["wins_from_rows"] or math.inf)
        assert not row["wins_to_rows"]
        won = [line[column] == QUANTUM for line in squares]
        assert won == [rows >= first for rows in CHART_SIZES]


# --- The note -------------------------------------------------------------------------------------

NOTE = ROOT / "experiments/kpi-sampling/notes/precision-against-reads.md"
UNITS = (
    (365.25 * 86400, "years"),
    (86400, "days"),
    (3600, "hours"),
    (60, "minutes"),
    (1, "seconds"),
    (0.001, "milliseconds"),
)
NAMES = ((1e12, "trillion"), (1e9, "billion"), (1e6, "million"))


def figure(value: float) -> str:
    """Two significant figures in plain digits."""
    return f"{float(f'{value:.2g}'):,.10g}"


def big(value: float | str) -> str:
    """Two significant figures, in millions, billions or trillions when that large."""
    value = float(value)
    for size, name in NAMES:
        if float(f"{value:.2g}") >= size:
            return f"{figure(value / size)} {name}"
    return figure(value)


def duration(seconds: float | str) -> str:
    """Two significant figures in the biggest unit that gives at least 1."""
    for size, name in UNITS:
        if float(f"{float(seconds) / size:.2g}") >= 1:
            amount = big(float(seconds) / size)
            return f"{amount} {name[:-1] if amount == '1' else name}"
    raise ValueError(f"{seconds} seconds is too short.")


def points(precision: float | str) -> str:
    """Percentage points, in plain digits."""
    return f"±{100 * float(precision):.8f}".rstrip("0").rstrip(".")


def pick(rows: list[Row], /, **wanted: object) -> Row:
    """The only row with these values."""
    (found,) = [row for row in rows if all(row[key] == str(v) for key, v in wanted.items())]
    return found


SHOWN = (0.1, 0.01, 0.001, 0.0001)


def gap(times: float | str) -> str:
    """How far apart the two are."""
    ratio = float(times)
    return f"{big(ratio)} times slower" if ratio >= 1 else f"{big(1 / ratio)} times quicker"


def main_table(table: list[Row], work: list[Row]) -> list[str]:
    """A trillion rows, cheap sampling, on one kind of hardware."""
    lines = []
    for precision in SHOWN:
        real, free = (
            pick(table, target_precision=precision, loading=read, profile=TYPICAL, sampling=CHEAP)
            for read in ("select-swap", "free")
        )
        used = pick(work, target_precision=precision)
        cells = [
            points(precision),
            f"{int(real['usual_sample_rows']):,}",
            duration(real["ordinary_seconds_at_2^40"]),
            f"{int(used['mean_filter_runs']):,}",
            duration(real["quantum_seconds_at_2^40"]),
            gap(real["times_slower_at_2^40"]),
            duration(free["quantum_seconds_at_2^40"]),
            gap(free["times_slower_at_2^40"]),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def start(row: Row) -> str:
    """Where quantum starts to win, from the slow ordinary machine to the fast one."""
    slow, fast = (row[f"{name}wins_from_rows"] for name in ("slow_machine_", ""))
    if not slow:
        return "none"
    if not fast:
        return f"{big(slow)}, or none"
    (first, unit), last = big(slow).rsplit(" ", 1), big(fast)
    return f"{first} to {last}" if last.endswith(unit) else f"{first} {unit} to {last}"


def free_table(table: list[Row]) -> list[str]:
    """Where quantum starts to win if reads are free, by what a sample costs."""
    lines = []
    for precision in SHOWN:
        cells = [points(precision)]
        for sampling in (CHEAP, MEASURED, DEAR):
            row = pick(
                table,
                target_precision=precision,
                loading="free",
                profile=TYPICAL,
                sampling=sampling,
            )
            cells.append(start(row))
        cells.append(duration(row["seconds_there"]))
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def hardware_table(table: list[Row]) -> list[str]:
    """Every kind of hardware at ±1 point."""
    lines = []
    for profile in PROFILES:

        def at(loading: str, sampling: str, name: str = profile.name) -> Row:
            return pick(
                table, target_precision=0.01, loading=loading, profile=name, sampling=sampling
            )

        real = at("select-swap", CHEAP)
        cells = [
            profile.label,
            duration(real["quantum_seconds_at_2^40"]),
            big(real["times_slower_at_2^40"]) + " times",
            big(at("free", CHEAP)["times_slower_at_2^40"]) + " times",
            start(at("free", MEASURED)),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def design_table(designs: list[Row]) -> list[str]:
    lines = []
    for name in SEGMENTS:
        size, best = (
            f"{100 * float(pick(designs, table=name, design=d)['rows_saved_by_formula']):.2g}%"
            for d in ("split by size", "best split")
        )
        lines.append(f"| {size} | {best} |")
    return lines


def squares_won(times: list[Row], sampling: str) -> int:
    """Squares of the chart up to a trillion rows that quantum wins with free reads."""
    lines = winners_at(times, TYPICAL, "free", sampling)
    upto = [line for rows, line in zip(CHART_SIZES, lines, strict=True) if rows <= 2**40]
    assert len(upto) * len(upto[0]) == 160
    return sum(name == QUANTUM for line in upto for name in line)


def prose() -> list[str]:
    """Every sentence in the note that quotes a result, filled in from the results files."""
    table, work, finer = committed(WINNERS), committed(WORK), committed(FINER)
    samples, designs, speeds = committed(SAMPLES), committed(DESIGNS), committed(SPEEDS)
    times, small, widths = committed(TIMES), committed(SMALL), committed(WIDTHS)

    def at(precision: float, loading: str, sampling: str, profile: str = TYPICAL) -> Row:
        rows = table if precision >= 1e-4 else finer
        return pick(
            rows, target_precision=precision, loading=loading, profile=profile, sampling=sampling
        )

    def closest(loading: str, sampling: str, profiles: tuple[str, ...]) -> Row:
        rows = [
            r
            for r in table
            if (r["loading"], r["sampling"]) == (loading, sampling) and r["profile"] in profiles
        ]
        return min(rows, key=lambda row: float(row["least_times_slower"]))

    everyone = tuple(profile.name for profile in PROFILES)
    finest_gap = at(0.0001, "select-swap", CHEAP)["times_slower_at_2^40"]
    nearest = [
        figure(float(closest("free", CHEAP, profiles)["least_times_slower"]))
        for profiles in ((TYPICAL,), everyone)
    ]
    real, free = at(0.01, "select-swap", CHEAP), at(0.01, "free", CHEAP)
    measured = at(0.01, "free", MEASURED)
    coarse, sizes = at(0.1, "select-swap", DEAR), pick(samples, target_precision=0.01)
    assert not any(
        row[f"{who}wins_from_rows"]
        for row in table
        if row["sampling"] == CHEAP
        for who in ("", "slow_machine_", "guaranteed_sample_")
    )
    assert not any(r["wins_from_rows"] for r in finer if r["loading"] != "free")
    trillion = {
        profile: pick(
            times, target_precision=0.01, loading="select-swap", profile=profile, rows=2**40
        )
        for profile in (TYPICAL, BEST)
    }
    # With real reads, nothing is won up to a trillion rows at any of the three sample prices.
    assert all(
        float(row[f"{who}wins_from_rows"] or math.inf) > 2**40
        for row in table
        if row["loading"] != "free"
        for who in ("", "slow_machine_", "guaranteed_sample_")
    )
    seconds = {
        rows: float(
            pick(times, target_precision=0.01, loading="select-swap", profile=TYPICAL, rows=rows)[
                "seconds_before_lookups"
            ]
        )
        for rows in (2**40, 2**60)
    }
    assert 0.5 < math.log(seconds[2**60] / seconds[2**40], 2) / 20 < 0.55
    dear_wins = [r for r in table if (r["loading"], r["sampling"]) == ("select-swap", DEAR)]
    dear_rows = [float(r["wins_from_rows"]) for r in dear_wins if r["wins_from_rows"]]
    # The earliest win with real reads, whoever owns the ordinary computer.
    first_real = min(
        (row for row in table if row["loading"] != "free" and row["slow_machine_wins_from_rows"]),
        key=lambda row: float(row["slow_machine_wins_from_rows"]),
    )
    assert first_real == at(0.1, "select-swap", DEAR, BEST)
    earliest_real = first_real["slow_machine_wins_from_rows"]
    by_row = at(0.01, "row by row", CHEAP)
    # The bigger the sample's price, the earlier the win, and only the dearest gives one.
    assert not any(
        row[f"{who}wins_from_rows"]
        for row in table
        if row["loading"] != "free" and row["sampling"] != DEAR
        for who in ("", "slow_machine_", "guaranteed_sample_")
    )
    together = committed(SIDE_BY_SIDE)

    def at_once(precision: float, loading: str, profile: str = BEST) -> Row:
        return pick(
            together, target_precision=precision, loading=loading, profile=profile, sampling=CHEAP
        )

    tie, coarsest = at_once(0.05, "free"), at_once(0.1, "free")
    ahead = float(tie["wins_from_rows"]), float(tie["wins_to_rows"])
    assert [r for r in together if r["sampling"] == CHEAP and r["wins_from_rows"]] == [tie]
    assert all(float(r["times_slower_at_2^40"]) > 1 for r in together if r["sampling"] == CHEAP)
    assert not coarsest["wins_from_rows"]
    assert float(coarsest["slow_machine_wins_to_rows"]) < 2**40
    in_batches = at_once(0.01, "select-swap", TYPICAL)
    real_together = min(
        float(r["slow_machine_wins_from_rows"] or math.inf)
        for r in together
        if r["loading"] != "free"
    )
    assert real_together > 2**40
    blocks = committed(BLOCK_IDEA)
    assert all("rough estimate" in row["quality"] for row in blocks)

    def whole_block(precision: float, profile: str) -> Row:
        return pick(blocks, target_precision=precision, profile=profile)

    one_read, best_read = (whole_block(0.002, name) for name in (TYPICAL, BEST))
    for precision in (0.1, 0.05, 0.02, 0.01, 0.005, 0.002):
        for row in (whole_block(precision, TYPICAL), whole_block(precision, BEST)):
            assert (row["method"], row["block_rows"]) == ("one block", "131072")
    # The standard read already holds a block of the same size, with 32 qubits for each row.
    held = pick(times, target_precision=0.01, loading="select-swap", profile=TYPICAL, rows=2**40)
    assert 0 <= int(held["logical_qubits"]) - 32 * 131072 < 200
    dear_time = float(best_read["ordinary_seconds_dear"])
    assert float(best_read["quantum_seconds"]) < dear_time < float(one_read["quantum_seconds"])
    averaged = whole_block(0.0001, TYPICAL)
    assert averaged["method"] == "average of blocks"
    drawn = [int(row["runs_within_target"]) for row in samples]
    right = [int(row["runs_containing_truth"]) for row in work]
    failing = [int(row["runs_containing_truth_with_failed_shots"]) for row in work]
    narrow = [float(r["widest_half_range"]) / float(r["target_precision"]) for r in work]
    finest = pick(work, target_precision=0.0001)
    dated = pick(designs, table="date order", design="blocks of rows")
    mixed = pick(designs, table="random order", design="blocks of rows")
    more = (float(dated["observed_precision"]) / float(mixed["observed_precision"])) ** 2
    speed = {row["method"]: row for row in speeds}
    quick, slow = speed["sample, cheap"], speed["sample, dear"]
    creep = speed["sample, as measured"]
    extra_rows = (more - 1) * int(dated["sample_rows"])
    assert extra_rows * float(quick["nanoseconds_per_sampled_row"]) < 0.5e6
    crossing = at(1e-8, "free", CHEAP)
    assert not at(1e-7, "free", CHEAP)["wins_from_rows"]
    chasing = [
        float(at(p, "select-swap", CHEAP)["least_times_slower"]) for p in (1e-5, 1e-6, 1e-7, 1e-8)
    ]
    return [
        f"{int(sizes['usual_sample_rows']):,} random rows",
        f"about {duration(real['ordinary_seconds_at_2^40'])}",
        f"about {duration(real['quantum_seconds_at_2^40'])}",
        f"{big(real['times_slower_at_2^40'])} times as long",
        f"{duration(free['quantum_seconds_at_2^40'])}, still "
        f"{big(free['times_slower_at_2^40'])} times as long",
        f"from about {big(measured['wins_from_rows'])} rows",
        f"where both take {duration(measured['seconds_there'])}",
        f"wins 0, {squares_won(times, MEASURED)} or {squares_won(times, DEAR)} of the 160 squares",
        f"only {int(pick(work, target_precision=0.01)['mean_filter_runs']):,} steps",
        f"still leaves it {big(finest_gap)} times slower",
        f"from about {big(coarse['wins_from_rows'])} rows",
        f"both would take {duration(coarse['seconds_there'])}",
        f"the sample needs {coarse['usual_sample_rows']} rows",
        f"from {big(min(dear_rows))} rows on the best hardware, or {big(earliest_real)} if the",
        f"(±10 points) from {big(earliest_real)} rows",
        f"to pick {coarse['usual_sample_rows']} rows. ",
        f"that is {coarse['measured_rows']} rows, more than the {coarse['usual_sample_rows']}",
        f"±5 points would take {1000 * float(tie['quantum_seconds_at_2^40']):.4g} milliseconds, "
        f"against {1000 * float(tie['ordinary_seconds_at_2^40']):.4g} for",
        f"needs {big(tie['physical_qubits'])} physical qubits",
        f"from {big(ahead[0])} to {big(ahead[1])} rows it is slightly ahead, by "
        f"{figure(1 / float(tie['least_times_slower']))} times at most",
        f"when {tie['usual_sample_rows']} would do",
        f"quantum is ahead from about {big(tie['slow_machine_wins_from_rows'])} to "
        f"{big(tie['slow_machine_wins_to_rows'])} rows",
        f"it is {figure(float(coarsest['times_slower_at_2^40']))} times quicker than the best",
        f"at ±1 point {figure(float(at_once(0.01, 'free')['times_slower_at_2^40']))} times",
        f"still takes {duration(in_batches['quantum_seconds_at_2^40'])} on fast gates, "
        f"{big(in_batches['times_slower_at_2^40'])} times as long",
        f"moves down to {big(real_together)} rows",
        f"loads {int(one_read['block_rows']):,} rows",
        f"one block of {int(one_read['block_rows']):,} is",
        f"needs {int(pick(samples, target_precision=0.002)['usual_sample_rows']):,} rows for",
        f"roughly {duration(one_read['quantum_seconds'])} on fast gates, or "
        f"{duration(best_read['quantum_seconds'])} on the best hardware",
        f"Dear sampling takes {duration(dear_time)}",
        f"cuts {duration(at(0.0001, 'select-swap', CHEAP)['quantum_seconds_at_2^40'])} to roughly "
        f"{duration(averaged['quantum_seconds'])} on fast gates",
        f"takes {duration(one_read['ordinary_seconds_cheap'])} where the quantum read",
        f"{duration(averaged['ordinary_seconds_cheap'])} where averaging",
        f"would take about {duration(by_row['quantum_seconds_at_2^40'])}",
        f"{nearest[0]} times slower on fast gates",
        f"{nearest[1]} times slower on the best hardware",
        f"{int(sizes['guaranteed_sample_rows']):,}",
        f"{min(drawn)} to {max(drawn)} of 1,000",
        f"{min(right)} to {max(right)} of 1,000",
        f"{min(failing)} to {max(failing)} of 1,000",
        f"{figure(100 * min(narrow))}% to {figure(100 * max(narrow))}%",
        f"up to {int(finest['longest_shot_grover_steps']):,} Grover steps",
        f"{int(dated['runs_within_target'])} of 1,000",
        f"{int(mixed['runs_within_target'])} of 1,000",
        f"{figure(float(dated['observed_precision']) * 100)} points",
        f"about {figure(more)} times as many blocks",
        f"100,000 rows took {duration(float(quick['milliseconds_fixed']) / 1000)}, and each extra "
        f"one {figure(float(quick['nanoseconds_per_sampled_row']))} nanoseconds",
        f"{figure(float(slow['nanoseconds_per_sampled_row']))} nanoseconds",
        f"{figure(float(creep['nanoseconds_per_row_in_table']))} nanoseconds",
        f"wins at {points(crossing['target_precision'])} points, on tables from "
        f"{big(crossing['wins_from_rows'])} rows",
        f"{duration(crossing['seconds_there'])}",
        f"{big(min(chasing))} to {big(max(chasing))} times",
        f"{sum(int(r['runs_containing_truth']) for r in small)} of "
        f"{sum(int(r['runs']) for r in small)}",
        f"{big(trillion[TYPICAL]['physical_qubits'])} physical qubits",
        *(
            f"{figure(float(pick(widths, loading=w, value_bits=1)['times_cheaper_than_32_bits']))}"
            " times"
            for w in ("select-swap", "free")
        ),
    ]


#: Numbers in the note that are settings or definitions, or are quoted from other people's papers.
NOT_OUR_RESULTS = (
    "about 12%",
    "a rate of 12%",
    "The rate is 12%",
    "±1 percentage point",
    "±1 point",
    "±1 on",
    "11% to 13%",
    "trillion rows (2^40)",
    "2^60 rows",
    "10 times finer costs it about 10 times the steps, against 100 times",
    "10 times finer than the last",
    "up to 100",
    "With 100 machines",
    "for 100 times the qubits",
    "±0.2",
    "±0.01 points",
    "±10 points",
    "±10 to",
    "±0.5 points",
    "between 6% and 18%",
    "2,048 neighbouring",
    "100 million rows",
    "100,000 rows",
    "about 98,000",
    "4-core",
    "32-bit",
    "4,096 rows",
    "1 error in 10,000",
    "1 time in 1,000",
    "(1 − rate) × (1.96 ÷ target)²",
    "tried it 1,000 times at each of 10 targets",
    "where 950 is expected",
    "at least 95% of the time",
    "tables of 8 and 16 visits",
    "a rate of 50%",
    "Similar: 11%, 13% and 15%",
    "Different: 4%, 16% and 48%",
    "Very different: 0.75% and 57%",
    # The two papers, checked at source.
    "(February 2026)",
    "August 2025",
    "Table 2",
    "about 1/ε",
    "section 4.3",
    "section 4.4",
    "Section 4.3",
    "section 4",
    "section 5",
    "section 7",
    "up to 8 rows",
)


def test_every_number_in_the_note_comes_from_the_results() -> None:
    text = NOTE.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```|\]\([^)]*\)|https?://\S+", " ", text, flags=re.DOTALL)
    text = " ".join(text.split())
    table = committed(WINNERS)
    checked = [
        *main_table(table, committed(WORK)),
        *free_table(table),
        *hardware_table(table),
        *design_table(committed(DESIGNS)),
        *prose(),
    ]
    missing = [phrase for phrase in checked if phrase not in text]
    assert not missing
    for phrase in sorted([*checked, *NOT_OUR_RESULTS], key=len, reverse=True):
        text = text.replace(phrase, " ")
    unchecked = [text[max(0, m.start() - 40) : m.end() + 20] for m in re.finditer(r"\d+", text)]
    assert not unchecked
    print(f"{len(checked)} statements in the note match the results files")
