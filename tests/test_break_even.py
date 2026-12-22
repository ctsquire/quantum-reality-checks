"""Check the break-even arithmetic on made-up curves, and rebuild all four results files."""

from __future__ import annotations

import csv
import math
import re
import sys
from collections.abc import Callable
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

import pytest
from qdk import Context

from reality_checks.data_warehouse import minimum
from reality_checks.data_warehouse.break_even import (
    RUNNER_SPREAD,
    Scan,
    attempts_on_a_large_table,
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
from reality_checks.data_warehouse.classical import Speed, Timing
from reality_checks.data_warehouse.count import expected_sample_size, sample_size
from reality_checks.data_warehouse.minimum import STEPS_PER_ROOT, find_minimum, step_budget
from reality_checks.data_warehouse.search import attempts_needed, find_match
from reality_checks.shared.resource_estimates import (
    PROFILES,
    HardwareProfile,
    LogicalCost,
    break_even,
    estimate,
    fit_block_costs,
    fit_costs,
    fit_swap_costs,
    improved,
    published_parameters,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from break_even import (
    ANY,
    BELOW,
    BEST_CASE,
    BLOCKS,
    CURVE_SIZES,
    CURVES,
    FAR,
    FITTED_BITS,
    FITTED_BLOCK_BITS,
    FITTED_SWAP_BITS,
    ONE,
    QUTE_SECONDS,
    SENSITIVITY,
    TABLE,
    Filter,
    Read,
    block_cost,
    build,
    can_run,
    classical,
    compare,
    curve,
    far_records,
    read_blocks,
    read_by_swap,
    read_free,
    runs,
    swap_cost,
    time_steps,
)
from minimum_finding import LIMITS
from where_search import ROOT, VALUE_BITS, filter_cost

SIZES = [2**bits for bits in range(10, 61, 2)]


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/data-warehouse"))


@pytest.fixture(scope="module")
def results() -> dict[Path, list[dict[str, Any]]]:
    return build()


# --- Finding a break-even on made-up curves -------------------------------------------------------


def ordinary(rows: int) -> float:
    return rows / 1e9


@pytest.mark.parametrize(
    ("quantum", "expected"),
    [
        pytest.param(lambda n: 1e-3 * math.sqrt(n), 1e12, id="crosses once"),
        pytest.param(lambda n: 1e-3 * n, None, id="grows as fast, so never crosses"),
        pytest.param(lambda n: 1e-12 * n**1.5, None, id="ahead at first, then behind for good"),
        pytest.param(lambda n: 1e-12 * n, 2**10, id="always ahead"),
        pytest.param(
            lambda n: ordinary(n) if n == 2**60 else 1.0 * n, 2**60, id="level at the end"
        ),
        pytest.param(
            lambda n: ordinary(n) if n == 2**10 else 1e-12 * n, 2**10, id="level at first"
        ),
        pytest.param(
            lambda n: ordinary(n) * (100 if 2**20 <= n <= 2**30 else 0.01),
            2**31,
            id="crosses twice, the last counts",
        ),
        pytest.param(
            lambda n: ordinary(n) * (0.01 if 2**20 <= n <= 2**30 else 100),
            None,
            id="ahead only in the middle",
        ),
    ],
)
def test_break_even_is_the_size_from_which_quantum_stays_ahead(
    quantum: Callable[[int], float], expected: float | None
) -> None:
    found = break_even(SIZES, [quantum(n) for n in SIZES], [ordinary(n) for n in SIZES])
    assert found == (None if expected is None else pytest.approx(expected, rel=1e-6))


# --- Steps in a run -------------------------------------------------------------------------------


@pytest.mark.parametrize("rows", [2**6, 2**12, 2**13, 2**16, 2**18])
def test_attempts_agree_with_checking_every_number_of_matches(rows: int) -> None:
    assert attempts_on_a_large_table(rows) == attempts_needed(rows, 0.01)


def test_attempts_grow_slowly_and_reject_bad_promises() -> None:
    assert attempts_on_a_large_table(2**40) < attempts_on_a_large_table(2**60) < 200
    for rows in (2**6, 2**40):
        with pytest.raises(ValueError, match="chance of a miss"):
            attempts_on_a_large_table(rows, 0)


def test_an_attempt_finds_a_match_at_least_one_time_in_four() -> None:
    """The two facts that stand in for checking every number of matches, checked on 512 rows."""
    rows = 512
    for matches in range(1, rows):
        angle = math.asin(math.sqrt(matches / rows))
        for choices in range(1, 40):
            hits = [math.sin((2 * j + 1) * angle) ** 2 for j in range(choices)]
            if matches > rows / 2 or choices >= 1 / math.sin(2 * angle):
                assert sum(hits) / choices >= 0.25 - 1e-12, (matches, choices)


@pytest.mark.parametrize("matches", [0, 1])
def test_average_steps_agree_with_playing_out_the_search(matches: int) -> None:
    """Follow ``search.find_match`` step for step, drawing each result from its exact chance."""
    rows, runs, random = 2**12, 4000, Random(9)
    angle, attempts = math.asin(math.sqrt(1 / rows)), attempts_needed(rows, 0.01)
    total = 0
    for _ in range(runs):
        limit = 1.0
        for _ in range(attempts):
            steps = random.randrange(math.ceil(limit))
            total += steps
            if matches and random.random() < math.sin((2 * steps + 1) * angle) ** 2:
                break
            limit = min(1.2 * limit, math.sqrt(rows))
    assert unknown_match_steps(rows, matches) == pytest.approx(total / runs, rel=0.05)


def test_steps_have_the_published_growth() -> None:
    assert known_match_steps(2**40) == math.floor(math.pi / 4 * 2**20)
    # Boyer et al. promise at most 4.5·√N steps on average when one row matches.
    assert known_match_steps(2**40) < unknown_match_steps(2**40, 1) < 4.5 * 2**20
    with pytest.raises(ValueError, match="four rows"):
        known_match_steps(2)
    with pytest.raises(ValueError, match="no matching row"):
        unknown_match_steps(16, 2)


def test_the_minimum_is_charged_what_the_search_runs() -> None:
    """The charge is the running search's own limit, and is close to the average it needs.

    Dürr & Høyer's 22.5·√N, charged at first, is about eight times too much.
    """
    charged = runs()["MIN"].steps
    for places in (8, 2**10, 2**22, 2**40, 2**60):
        assert charged(places) == step_budget(places)
    assert 2.68 * 2**20 < charged(2**40) < 3 * 2**20
    assert charged(2**40) < 2 * unknown_match_steps(2**40, 1)


def test_the_note_gives_the_effect_of_a_safer_charge(
    context: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The charge is not proved for big tables, so the MIN note says what twice as much would do."""
    scan = classical()["MIN", "scan"]
    below = runs()["MIN"].marks
    ones = runs()[BEST_CASE].marks
    work = {
        "free": {below: read_free(context, below)},
        BLOCKS: {marks: read_blocks(context, marks) for marks in (ones, below)},
    }
    (typical,) = [profile for profile in PROFILES if profile.name == TYPICAL]

    def crossings() -> tuple[list[float], list[int]]:
        free = compare(
            "MIN", "scan", "free", TYPICAL, curve(work, "MIN", "free", typical, SIZES).seconds, scan
        )
        far = [row for row in far_records(work) if row["query"] == "MIN"]
        caught = [
            sum(
                bool(row["extrapolated_break_even_rows"])
                for row in far
                if row["duckdb_machine"] == machine
            )
            for machine in ("fast", "slow")
        ]
        for profile, machine in product(PROFILES, (scan.fast, scan.slow)):
            line = curve(work, "MIN", BLOCKS, profile, SIZES).seconds
            assert break_even(SIZES, line, [machine.seconds(size) for size in SIZES]) is None
        return [free["break_even_rows_slow_runner"], free["break_even_rows"]], caught

    rows, caught = crossings()
    monkeypatch.setattr(minimum, "STEPS_PER_ROOT", 5.4)
    safer_rows, safer_caught = crossings()
    assert (caught, safer_caught) == ([1, 3], [1, 1])
    assert [round(after / before) for before, after in zip(rows, safer_rows, strict=True)] == [4, 4]
    low, high = (float(f"{count / 1e12:.2g}") for count in safer_rows)
    note = LIMITS.parents[1] / "notes/minimum-finding.md"
    text = " ".join(note.read_text(encoding="utf-8").split())
    for claim in (
        f"quantum would then catch up at {low:,.0f} to {high:,.0f} trillion rows",
        "about four times later",
        "on 1 of the 8 hardware models, not 3",
    ):
        assert claim in text


# --- Ordinary times -------------------------------------------------------------------------------


def timing(rows: int, milliseconds: float) -> Timing:
    return Timing(rows, "uniform", "made up", 9, milliseconds, milliseconds, milliseconds)


def test_slow_runner_takes_longer_by_the_measured_spread() -> None:
    scan = Scan.of([timing(10**7, 3.0), timing(10**8, 21.0)])
    assert scan.fast.seconds(10**8) == pytest.approx(0.021)
    assert scan.slow.seconds(10**8) == pytest.approx(0.021 * RUNNER_SPREAD)


def test_a_sample_is_flat_or_growing_and_never_dearer_than_counting() -> None:
    count = [timing(10**7, 3.0), timing(10**8, 21.0)]
    rival = sample_or_count(count, [timing(10**7, 0.5), timing(10**8, 1.4)])
    assert rival.fast.seconds(10**12) == pytest.approx(0.0014)
    assert rival.slow.seconds(10**12) == pytest.approx(RUNNER_SPREAD * (0.0004 + 1e12 * 1e-11))
    for rows in (10, 10**3, 10**9, 10**12):
        assert rival.fast.seconds(rows) <= Scan.of(count).fast.seconds(rows)
        assert rival.slow.seconds(rows) <= Scan.of(count).slow.seconds(rows)
    assert rival.fast.seconds(10) == pytest.approx(0.001, rel=1e-4)  # counting ten rows


# --- What would have to change --------------------------------------------------------------------


def test_speed_up_to_stay_ahead_gives_a_break_even_at_the_deadline() -> None:
    speed, deadline = Speed("made up", 0.0, 1e9), 3600.0
    ordinary_times = [speed.seconds(n) for n in SIZES]
    quantum = [math.sqrt(n) for n in SIZES]
    factor = speed_up_to_stay_ahead(deadline, speed, SIZES, quantum)
    assert factor is not None
    assert factor == pytest.approx(math.sqrt(3.6e12) / 3600)
    # With that speed-up the break-even is the table DuckDB finishes exactly on the deadline.
    found = break_even(SIZES, [seconds / factor for seconds in quantum], ordinary_times)
    assert found == pytest.approx(rows_within(speed, deadline), rel=1e-6)
    # Any less and the break-even comes too late.
    late = break_even(SIZES, [seconds / factor * 1.1 for seconds in quantum], ordinary_times)
    assert late is not None
    assert late > rows_within(speed, deadline)
    # The gap only ever shrinks here, so the biggest table is also the easiest one to draw level on.
    level = speed_up_to_draw_level(deadline, speed, SIZES, quantum)
    assert level[0] == pytest.approx(factor)
    assert level[1] == pytest.approx(3.6e12)


def test_the_easiest_table_to_draw_level_on_can_be_a_small_one() -> None:
    """A fixed start-up time makes the ordinary computer look slow on tiny tables."""
    speed = Speed("made up", 1000.0, 1e9)
    quantum = [100 * (n / 1e9) ** 0.8 + 5 for n in SIZES]
    level, rows = speed_up_to_draw_level(3600, speed, SIZES, quantum)
    assert rows == SIZES[0]
    assert level == pytest.approx(5, rel=0.01)
    lasting = speed_up_to_stay_ahead(3600, speed, SIZES, quantum)
    assert lasting is not None
    assert lasting > 3 * level


def test_no_speed_up_lasts_if_quantum_grows_as_fast_as_the_scan() -> None:
    speed = Speed("made up", 0.0, 1e9)
    for power in (1.0, 1.02, 1.5):
        quantum = [500 * ordinary(n) * (n / 2**10) ** (power - 1) for n in SIZES]
        assert growth_power(SIZES, quantum) == pytest.approx(power)
        assert speed_up_to_stay_ahead(10, speed, SIZES, quantum) is None
        assert speed_up_to_draw_level(10, speed, SIZES, quantum)[0] == pytest.approx(500)


def test_deadlines_and_sizes_must_make_sense() -> None:
    with pytest.raises(ValueError, match="cannot even start"):
        rows_within(Speed("made up", 5.0, 1e9), 0.001)
    with pytest.raises(ValueError, match="outside the sizes"):
        time_at(5, [10, 20], [1, 2])
    assert time_at(20, [10, 40], [1, 4]) == pytest.approx(2)


def test_reliability_needed_is_the_smallest_factor_that_is_enough() -> None:
    assert reliability_needed({1000: 0.5, 1: 13.0, 10: 1.1, 100: 0.9}) == 100
    assert reliability_needed({1: 1.0, 10: 0.5}) == 1
    assert reliability_needed({1: 5.0, 10: 1.1}) is None
    assert reliability_needed({1: None, 10: None}) is None


@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.name)
def test_better_hardware_goes_through_the_estimators_own_settings(profile: HardwareProfile) -> None:
    job = LogicalCost(100, ccz_gates=10**9, measurements=10**9)
    before = estimate(1, job, profile)
    for faster in (2, 10, 50):
        quick = estimate(1, job, improved(profile, faster=faster))
        assert quick.runtime_seconds * faster == pytest.approx(before.runtime_seconds, rel=1e-9)
        assert quick.physical_qubits == before.physical_qubits
    reliable = estimate(1, job, improved(profile, more_reliable=1000))
    assert reliable.code_distance < before.code_distance
    assert reliable.runtime_seconds / before.runtime_seconds == pytest.approx(
        reliable.code_distance / before.code_distance
    )
    changes = dict(improved(profile, more_reliable=10).changes)
    assert changes["tGateErrorRate"] == published_parameters(profile)["tGateErrorRate"] / 10


def test_times_the_estimator_would_round_are_refused() -> None:
    with pytest.raises(ValueError, match="whole number"):
        improved(PROFILES[2], faster=3)
    with pytest.raises(ValueError, match="at least 1"):
        improved(PROFILES[2], more_reliable=0.5)


# --- Costs of reading a big table -----------------------------------------------------------------


def test_fitted_costs_match_a_larger_table_counted_directly(context: Context) -> None:
    """Every count must be exactly right on a table four times bigger than any in the fit."""
    bits = max(FITTED_BITS) + 2
    row = fit_costs({2**b: filter_cost(context, b, False, True) for b in FITTED_BITS})
    assert row.predict(2**bits) == filter_cost(context, bits, False, True)
    swap = fit_swap_costs(
        {(2**b, k): swap_cost(context, b, k) for b in FITTED_BITS for k in FITTED_SWAP_BITS}
    )
    for swap_bits in (4, 6):
        assert swap.predict(2**bits, swap_bits) == swap_cost(context, bits, swap_bits)
    with pytest.raises(ValueError, match="block cannot be larger"):
        swap.predict(2**10, 11)


def test_the_swap_block_chosen_is_the_quickest(context: Context) -> None:
    """Compare with counting every block size directly on 4,096 rows, then check the big table."""
    chosen = {rows: read for rows, (read,) in read_by_swap(context, ANY).items()}
    direct = {k: swap_cost(context, 12, k) for k in range(8)}
    assert time_steps(chosen[2**12].step) == min(time_steps(cost) for cost in direct.values())
    ordinary_read = filter_cost(context, 12, False, True)
    assert chosen[2**12].step.ccz_gates < ordinary_read.ccz_gates / 4
    # Theory: about √(N ÷ value bits) rows in a block, and about √(N × value bits) gates each for
    # loading the blocks and for swapping.
    assert chosen[2**40].block_rows == 2**17
    assert chosen[2**40].step.ccz_gates == pytest.approx(3 * 2**22 + 2 * 2**20, rel=0.001)


@pytest.mark.parametrize("marks", [ONE, ANY, BELOW], ids=["one match", "any", "below"])
def test_block_search_costs_match_bigger_direct_counts(context: Context, marks: Filter) -> None:
    """The fit uses 64 and 128 rows a block on up to 16,384. Check other blocks on 65,536 too.

    The smallest blocks leave clearing the read needing the most qubits, which the fit cannot see.
    """
    model = fit_block_costs(
        {
            (2**b, k): block_cost(context, b, k, marks)
            for b in FITTED_BITS
            for k in FITTED_BLOCK_BITS
        },
        VALUE_BITS,
    )
    for bits, block_bits in ((14, 3), (16, 5), (16, 7)):
        assert model.predict(2**bits, block_bits) == block_cost(context, bits, block_bits, marks)
    with pytest.raises(ValueError, match="at least two blocks"):
        model.predict(2**10, 10)


def test_the_search_block_chosen_is_the_quickest(context: Context) -> None:
    chosen = read_blocks(context, ONE)
    direct = [Read(block_cost(context, 12, k, ONE), 2 ** (12 - k), 2**k) for k in range(11)]
    assert max(chosen[2**12], key=lambda read: read.places) in direct
    assert min(read.depth for read in chosen[2**12]) == min(read.depth for read in direct)
    # Theory: a step costs about 4 time steps a block to load and 156 a row to filter, and a search
    # takes √blocks steps. That is quickest at √(3 × 4 × rows ÷ 156) rows in a block, so the total
    # grows as rows^0.75.
    for rows in (2**40, 2**60):
        best = max(read.block_rows or 0 for read in chosen[rows])
        assert best / math.sqrt(12 * rows / 156) == pytest.approx(1, rel=0.42)
    depths = [min(read.depth for read in chosen[rows]) for rows in (2**40, 2**60)]
    assert growth_power([2**40, 2**60], depths) == pytest.approx(0.75, abs=0.001)


def test_too_many_physical_qubits_to_count_is_an_error() -> None:
    """The estimator's count wraps round near 2^64 without a warning."""
    fits, too_big = (LogicalCost(2**bits, ccz_gates=10**9) for bits in (40, 60))
    assert estimate(1, fits, PROFILES[3]).physical_qubits > 2**40
    with pytest.raises(OverflowError, match="too many to count"):
        estimate(1, too_big, PROFILES[3])


def test_swap_fit_refuses_too_few_sizes() -> None:
    with pytest.raises(ValueError, match="at least six"):
        fit_swap_costs({(2**b, 3): LogicalCost(1) for b in range(10, 13)})
    with pytest.raises(ValueError, match="at least six"):
        fit_block_costs({(2**b, 3): LogicalCost(1) for b in range(10, 13)}, 32)


# --- Searching over blocks ------------------------------------------------------------------------


@pytest.mark.parametrize("block_rows", [2, 4])
@pytest.mark.parametrize("below", [False, True])
def test_block_search_finds_rows_in_part_filled_tables(
    context: Context, block_rows: int, below: bool
) -> None:
    """Spare rows must never match, and matches that share a block must not cancel out.

    Every row returned must be right. A match may be missed 1 time in 100, so misses are counted.
    """
    context.set_quantum_seed(9)
    random = Random(9)
    ordinary_value, match = (9, 2) if below else (2, 9)
    searches = missed = 0
    for matching_rows in ([12], [0, 1], [4, 5, 6, 7], [3, 4, 12], []):
        table = [match if row in matching_rows else ordinary_value for row in range(13)]
        for _ in range(200 if matching_rows else 6):
            found = find_match(context, table, 5, random, below=below, block_rows=block_rows)
            assert found.row is None or found.row in matching_rows
            assert found.total_checks == found.oracle_calls + block_rows * found.attempts
            if matching_rows:
                searches += 1
                missed += found.row is None
    print(f"Missed a match in {missed} of {searches} searches")
    assert missed <= 0.01 * searches + 4 * math.sqrt(0.01 * 0.99 * searches)


def test_known_match_block_search_succeeds_as_often_as_theory_says(context: Context) -> None:
    """32 rows in blocks of 4 leave 8 places: two steps should find the block 94.5% of the time."""
    context.set_quantum_seed(9)
    random, runs, steps = Random(9), 1000, known_match_steps(8)
    search = context.code.RealityChecks.DataWarehouse.SearchBlocksOnce
    hits = 0
    for _ in range(runs):
        row = random.randrange(32)
        table = [200 if place == row else random.randrange(100) for place in range(32)]
        hits += search(table, 2, 8, 150, False, True, steps) == row // 4
    theory = math.sin((2 * steps + 1) * math.asin(math.sqrt(1 / 8))) ** 2
    print(f"The right block in {hits} of {runs} runs; theory says {theory:.1%}")
    assert theory == pytest.approx(0.945, abs=0.001)
    assert hits / runs == pytest.approx(theory, abs=4 * math.sqrt(theory * (1 - theory) / runs))


def test_blocks_give_the_true_minimum_as_often_as_promised(context: Context) -> None:
    """Including part-filled tables, repeated values and a minimum in a spare row's block."""
    context.set_quantum_seed(9)
    random, right, runs = Random(9), 0, 0
    for rows, block_rows in ((13, 4), (16, 2), (16, 4), (9, 4)):
        for _ in range(5):
            table = [random.randrange(3, 16) for _ in range(rows)]
            table[-1] = 2
            result = find_minimum(context, table, random, block_rows=block_rows)
            assert table[result.row] == result.value
            assert result.oracle_calls <= step_budget(16 // block_rows)
            right += result.value == min(table)
            runs += 1
    print(f"The true minimum in {right} of {runs} runs")
    # The promise is half. On lists this short, luck alone does much better, so nearly all succeed.
    # Reading only the first row of each measured block gets about half right, and must fail here.
    assert right >= 18


def test_block_sizes_that_make_no_sense_are_refused(context: Context) -> None:
    for block_rows in (0, 3, 8):
        with pytest.raises(ValueError, match="Blocks must hold"):
            find_match(context, [1] * 8, 5, Random(1), block_rows=block_rows)


# --- Results --------------------------------------------------------------------------------------


def committed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


@pytest.mark.parametrize("path", [CURVES, TABLE, SENSITIVITY, FAR], ids=lambda p: p.stem)
def test_results_reproduce_the_committed_csv(
    results: dict[Path, list[dict[str, Any]]], path: Path
) -> None:
    rebuilt = [{key: str(value) for key, value in row.items()} for row in results[path]]
    print(f"{path.name}: {len(rebuilt)} rows rebuilt")
    assert rebuilt == committed(path)


@pytest.mark.parametrize("path", [CURVES, TABLE, SENSITIVITY, FAR], ids=lambda p: p.stem)
def test_every_result_names_its_versions(path: Path) -> None:
    assert all(row["qdk_version"] and row["estimator_api"] for row in committed(path))


# --- The note -------------------------------------------------------------------------------------

NOTE = ROOT / "experiments/data-warehouse/notes/break-even.md"
MINUTE, YEAR = 60, 365.25 * 86400
UNITS = (
    (YEAR, "years"),
    (86400, "days"),
    (3600, "hours"),
    (MINUTE, "minutes"),
    (1, "seconds"),
    (0.001, "milliseconds"),
)
NAMES = ((1e12, "trillion"), (1e9, "billion"), (1e6, "million"))
TYPICAL, BEST = "qubit_gate_ns_e4/surface_code", "qubit_maj_ns_e6/floquet_code"

Row = dict[str, str]


def figure(value: float) -> str:
    """Two significant figures in plain digits."""
    return f"{float(f'{value:.2g}'):,.10g}"


def big(value: float) -> str:
    """Two significant figures, in millions, billions or trillions when that large."""
    for size, name in NAMES:
        if float(f"{value:.2g}") >= size:
            return f"{figure(value / size)} {name}"
    return figure(value)


def duration(seconds: float) -> str:
    """Two significant figures in the biggest unit that gives at least 1."""
    for size, name in UNITS:
        if float(f"{seconds / size:.2g}") >= 1:
            return f"{big(seconds / size)} {name}"
    raise ValueError(f"{seconds} seconds is too short.")


def one(rows: list[Row], /, **wanted: object) -> Row:
    """The only row with these values."""
    (found,) = [row for row in rows if all(row[key] == str(v) for key, v in wanted.items())]
    return found


def span(low: str, high: str) -> str:
    """Join two ends of a range, naming the unit once if both share it."""
    (first, unit), other = low.rsplit(" ", 1), high.rsplit(" ", 1)[1]
    return f"{first} to {high}" if unit == other else f"{low} to {high}"


def compared(row: Row) -> str:
    """How far apart the two are at a trillion rows."""
    times = float(row["times_slower_at_2^40"])
    return f"{big(times)} times slower" if times >= 1 else f"{big(1 / times)} times quicker"


def crossing(row: Row) -> str:
    """The break-even against a slow machine, then against a fast one."""
    fast, slow = row["break_even_rows"], row["break_even_rows_slow_runner"]
    if fast:
        return span(big(float(slow)), big(float(fast)))
    return f"{big(float(slow))}, or none" if slow else "none"


def best_read(query: str) -> str:
    """The quickest real way to read the table for this query."""
    return BLOCKS if can_run(query, BLOCKS) else "select-swap"


def query_table(table: list[Row]) -> list[str]:
    """The note's first table: every query at a trillion rows on one kind of hardware."""
    lines = []
    for query, method in dict.fromkeys((r["query"], r["ordinary_method"]) for r in table):
        real, free = (
            one(table, query=query, ordinary_method=method, loading=loading, profile=TYPICAL)
            for loading in (best_read(query), "free")
        )
        fast, slow = (
            duration(float(real[f"ordinary_seconds{end}_at_2^40"])) for end in ("", "_slow_runner")
        )
        against = {"scan": "", "exact count": ", against an exact count"}
        lines.append(
            f"| {query}{against.get(method, ', against a sample')} | {span(fast, slow)}"
            f" | {duration(float(real['quantum_seconds_at_2^40']))} | {compared(real)}"
            f" | {duration(float(free['quantum_seconds_at_2^40']))} | {compared(free)}"
            f" | {crossing(free)} |"
        )
    return lines


def hardware_table(table: list[Row], needs: list[Row], estimates: list[Row]) -> list[str]:
    """The note's second table: the best case on every kind of hardware."""
    lines = []
    for profile in PROFILES:
        at = {"query": BEST_CASE, "profile": profile.name}
        real, free = (one(table, **at, loading=loading) for loading in (BLOCKS, "free"))
        need = one(needs, **at, loading=BLOCKS, deadline="working day", times_more_reliable=1)
        size = one(estimates, **at, loading=BLOCKS, rows=2**40)
        cells = [
            profile.label,
            duration(float(real["quantum_seconds_at_2^40"])),
            compared(real),
            big(float(size["physical_qubits"])),
            speed_up(need),
            duration(float(free["quantum_seconds_at_2^40"])),
            crossing(free),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def speed_up(need: Row) -> str:
    factor = float(need["speed_up_to_stay_ahead"])
    return "fast enough" if factor <= 1 else f"{big(factor)} times"


def deadline_table(needs: list[Row]) -> list[str]:
    """The note's third table: what the best case needs for each deadline."""
    lines = []
    for deadline in ("working day", "week", "month"):
        at = {"profile": TYPICAL, "deadline": deadline}
        first, rarer = (
            one(needs, **at, loading=BLOCKS, times_more_reliable=factor) for factor in (1, 1000)
        )
        free = one(needs, **at, loading="free", times_more_reliable=1)
        rows = big(float(first["largest_table_rows"]))
        cells = [f"A {deadline}", f"{rows} rows", *map(speed_up, (first, rarer, free))]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def power_of_two(rows: str) -> str:
    return f"2^{math.log2(float(rows)):.0f} rows"


def met_by_minimum(far: list[Row], machine: str) -> list[Row]:
    """The hardware on which MIN catches up with DuckDB past 2^60 rows, soonest first."""
    rows = [row for row in far if (row["query"], row["duckdb_machine"]) == ("MIN", machine)]
    assert len(rows) == len(PROFILES)
    met = [row for row in rows if row["extrapolated_break_even_rows"]]
    return sorted(met, key=lambda row: float(row["extrapolated_break_even_rows"]))


def times_the_steps_to_be_surer() -> str:
    """How many times its step limit MIN would need to be right 99% of the time."""
    (row,) = [
        row
        for row in committed(LIMITS)
        if (row["places"], row["table"]) == (str(2**40), "all different")
    ]
    return figure(float(row["steps_per_root_to_be_right_99%"]) / STEPS_PER_ROOT)


def prose(table: list[Row], needs: list[Row], estimates: list[Row], far: list[Row]) -> list[str]:
    """Every sentence in the note that quotes a result, filled in from the results files."""

    def at_a_trillion(loading: str, profile: str = TYPICAL, query: str = BEST_CASE) -> Row:
        rows = [row for row in table if row["ordinary_method"] != "quickest of sample and count"]
        return one(rows, query=query, loading=loading, profile=profile)

    def quantum(row: Row) -> str:
        return duration(float(row["quantum_seconds_at_2^40"]))

    def slower(row: Row) -> str:
        return big(float(row["times_slower_at_2^40"]))

    def need(factor: int, deadline: str = "working day") -> Row:
        at = {"loading": BLOCKS, "profile": TYPICAL, "times_more_reliable": factor}
        return one(needs, **at, deadline=deadline)

    def sized(loading: str, rows: int = 2**40, profile: str = TYPICAL) -> Row:
        return one(estimates, query=BEST_CASE, loading=loading, profile=profile, rows=rows)

    def growth(loading: str, count: bool = False) -> str:
        powers = [
            float(row["growth_power"])
            for row in table
            if row["loading"] == loading
            and ("COUNT" in row["query"]) == count
            and row["profile"] in names
        ]
        low, high = f"{min(powers):.2f}", f"{max(powers):.2f}"
        return low if low == high else f"{low} to {high}"

    def meeting(profile: str) -> Row:
        return one(far, query=BEST_CASE, profile=profile, duckdb_machine="fast")

    names = {profile.name for profile in PROFILES}
    block, swap, by_row, free = (
        at_a_trillion(name) for name in (BLOCKS, "select-swap", "row by row", "free")
    )
    bare = one(table, profile="no error correction, 50 ns a step")
    qute = one(table, loading="as Qute")
    fast, slow = (float(block[f"ordinary_seconds{end}_at_2^40"]) for end in ("", "_slow_runner"))
    scanned = classical()[BEST_CASE, "scan"].fast.seconds(2**30)
    counts = [at_a_trillion("select-swap", profile.name, "COUNT within 1%") for profile in PROFILES]
    earliest = min(
        (row for row in counts if row["break_even_rows"]),
        key=lambda row: float(row["break_even_rows"]),
    )
    crossed, crossed_slow = (
        sum(row[f"break_even_rows{end}"] != "" for row in counts) for end in ("", "_slow_runner")
    )
    ratios = {
        query: max(
            float(row["strict_rule_ratio_at_2^40"])
            for row in table
            if row["query"].startswith(query) and row["strict_rule_ratio_at_2^40"]
        )
        for query in ("MIN", "COUNT")
    }
    met, met_slow = met_by_minimum(far, "fast"), met_by_minimum(far, "slow")
    assert [row["profile"] for row in met] == [BEST]
    # No WHERE or MIN line with real reads crosses, against either machine, by 2^60 rows.
    assert not any(
        row["break_even_rows"] or row["break_even_rows_slow_runner"]
        for row in table
        if row["loading"] in (BLOCKS, "select-swap", "row by row") and "COUNT" not in row["query"]
    )
    # Nor does the 0.1% COUNT, nor any COUNT with real reads against a sample.
    assert not any(
        row["break_even_rows"] or row["break_even_rows_slow_runner"]
        for row in table
        if row["loading"] in ("select-swap", "row by row")
        and (row["query"] == "COUNT within 0.1%" or "sample" in row["ordinary_method"])
    )
    # No speed-up lasts for the two reads that grow as fast as the scan.
    assert not any(
        row["speed_up_to_stay_ahead"]
        for row in needs
        if row["loading"] in ("select-swap", "row by row")
    )
    assert {
        row["times_more_reliable"]
        for row in needs
        if row["reliability_enough_alone"] and row["loading"] == BLOCKS
    } == set()
    typical, best = meeting(TYPICAL), meeting(BEST)
    for machine in ("fast", "slow"):
        never = [
            row["profile"]
            for row in far
            if (row["query"], row["duckdb_machine"]) == (BEST_CASE, machine)
            and not row["extrapolated_break_even_rows"]
        ]
        assert never == [
            "qubit_gate_us_e3/surface_code",
            "qubit_gate_us_e4/surface_code",
            "qubit_maj_ns_e4/surface_code",
        ]

    def split_ten_ways(loading: str) -> str:
        """How much quicker the best case is on a tenth of a trillion rows."""
        at = {"query": BEST_CASE, "loading": loading, "profile": TYPICAL}
        times = [float(one(estimates, **at, rows=n)["quantum_seconds"]) for n in CURVE_SIZES]
        return figure(times[-1] / time_at(CURVE_SIZES[-1] / 10, CURVE_SIZES, times))

    level = need(1)
    return [
        f"DuckDB on one 4-core machine would take about {span(duration(fast), duration(slow))}",
        f"would take about {quantum(block)}, or {slower(block)} times as long",
        f"about {big(float(sized(BLOCKS)['physical_qubits']))} physical qubits",
        f"it would still take {quantum(at_a_trillion(BLOCKS, BEST))}, or "
        f"{slower(at_a_trillion(BLOCKS, BEST))} times as long",
        f"still {big(float(typical['times_slower_at_2^60']))} times slower",
        f"at about {power_of_two(typical['extrapolated_break_even_rows'])}, "
        f"after {duration(float(typical['seconds']))}",
        f"{power_of_two(best['extrapolated_break_even_rows'])} and "
        f"{duration(float(best['seconds']))}",
        f"{big(float(best['physical_qubits']))} physical qubits",
        f"On {len(never)} of the {len(PROFILES)} hardware models they had not met",
        f"about {split_ten_ways(BLOCKS)} times faster with real reads, or "
        f"{split_ten_ways('free')} times if reads were free",
        f"√10, about {math.sqrt(10):.1f} times, fewer steps",
        f"{big(float(typical['physical_qubits']))} physical qubits",
        f"about {big(float(level['speed_up_to_stay_ahead']))} times faster to break even within a "
        "working day",
        f"That means on {big(float(level['largest_table_rows']))} rows",
        f"working day, on {big(float(level['largest_table_rows']))} rows",
        f"needed ({big(float(level['largest_table_rows']))} rows)",
        f"it would take {quantum(free)}, {slower(free)} times as long as DuckDB",
        f"at about {big(float(free['break_even_rows']))} rows",
        f"where both take {duration(float(free['break_even_seconds']))}",
        f"{int(sized(BLOCKS)['block_rows']):,} rows",
        f"{figure(float(sized(BLOCKS)['logical_qubits']) / 1e6)} million error-corrected qubits",
        f"needs {sized('free')['logical_qubits']}",
        *(
            f"| rows^{growth(row['loading'])} | {quantum(row)} |"
            for row in (block, swap, by_row, free)
        ),
        f"rows^{growth('select-swap', count=True)}",
        f"On {crossed} of the {len(PROFILES)} hardware models",
        f"{crossed_slow} against the slower DuckDB time",
        f"at {big(float(earliest['break_even_rows']))} rows, where both take "
        f"{duration(float(earliest['break_even_seconds']))}",
        f"{big(float(level['speed_up_to_draw_level']))} times on "
        f"{int(float(level['rows_where_level'])):,} rows",
        f"still {big(float(need(10**6)['speed_up_to_stay_ahead']))} times too slow",
        f"it is {big(float(need(10**15)['speed_up_to_stay_ahead']))} times too slow",
        f"{len(met)} of the {len(PROFILES)} models, the most favourable, at about "
        f"{power_of_two(met[0]['extrapolated_break_even_rows'])} and after "
        f"{duration(float(met[0]['seconds']))}",
        f"caught up on {len(met_slow)} of them, from about "
        f"{power_of_two(met_slow[0]['extrapolated_break_even_rows'])} and "
        f"{duration(float(met_slow[0]['seconds']))}",
        f"about {times_the_steps_to_be_surer()} times as many steps",
        f"up to {ratios['MIN']:.1f} times as long",
        f"up to {ratios['COUNT']:.1f} times as long",
        f"{big(float(bare['break_even_rows']))} rows",
        f"{duration(float(bare['break_even_seconds']))} there",
        f"DuckDB would take about {duration(scanned)}",
        f"about {big(QUTE_SECONDS / scanned)} times quicker",
        f"near {big(float(qute['break_even_rows']))} rows",
        f"{duration(float(sized('free', 2**30)['quantum_seconds']))} with free reads",
        f"{duration(float(sized(BLOCKS, 2**30)['quantum_seconds']))} with real ones",
        f"{RUNNER_SPREAD} times as long",
        f"{expected_sample_size(0.01, 0.1):,} random rows",
        f"{sample_size(0.01):,} to guarantee it",
    ]


#: Numbers in the note that are definitions, or are quoted from other people's papers.
NOT_OUR_RESULTS = (
    "1,000 rows to 2^60",
    "a trillion rows (2^40)",
    "2^60 rows",
    "2^64",
    "1,000 to 16,384 rows",
    "65,536 rows",
    "100 million rows",
    "32-bit",
    "4-core",
    "1 error in 10,000",
    "1 error in 1,000",
    "1 time in 1,000",
    "8 hours",
    "30 days",
    "2.7 × √N",
    "about 8 times higher",
    "99% of the time",
    "50 nanoseconds",
    "1,000 times",
    "a million times",
    "10^15 times",
    "95% of the time",
    "1% of the time",
    "10 ordinary machines",
    "10 quantum computers",
    "to within 1%",
    "the 1% estimate",
    "0.1%",
    "1 row in 10",
    "rows^1, so",
    "2, 5, 10 and 50 times",
    # Qute and QuarkDB, checked at source.
    "(February 2026)",
    "(November 2026)",
    "2^30 rows",
    "219 seconds",
    "2^10 rows",
    "2% of rows",
    "section 6",
    "section 7",
    "section 8",
    "Figure 5",
    "72-qubit",
    "Section VI-A",
    "Section VI-B",
    "33 join queries",
    "1,029,842 rows",
    "2.14 times",
    "13.53 times",
    "PostgreSQL 18.4",
    "Q16 and Q17",
    "2.41 and 2.90 times",
)


def test_every_number_in_the_note_comes_from_the_results() -> None:
    text = NOTE.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```|\]\([^)]*\)|https?://\S+", " ", text, flags=re.DOTALL)
    text = " ".join(text.split())
    table, needs = committed(TABLE), committed(SENSITIVITY)
    estimates, far = committed(CURVES), committed(FAR)
    checked = [
        *query_table(table),
        *hardware_table(table, needs, estimates),
        *deadline_table(needs),
        *prose(table, needs, estimates, far),
    ]
    missing = [phrase for phrase in checked if phrase not in text]
    assert not missing
    for phrase in sorted([*checked, *NOT_OUR_RESULTS], key=len, reverse=True):
        text = text.replace(phrase, " ")
    unchecked = [text[max(0, m.start() - 40) : m.end() + 20] for m in re.finditer(r"\d+", text)]
    assert not unchecked
    print(f"{len(checked)} statements in the note match the results files")
