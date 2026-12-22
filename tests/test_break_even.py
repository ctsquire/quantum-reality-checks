"""Check the break-even arithmetic on made-up curves, and rebuild all three results files."""

from __future__ import annotations

import csv
import math
import sys
from collections.abc import Callable
from pathlib import Path
from random import Random
from typing import Any

import pytest
from qdk import Context

from reality_checks.data_warehouse.break_even import (
    RUNNER_SPREAD,
    Scan,
    attempts_on_a_large_table,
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
from reality_checks.data_warehouse.classical import Speed, Timing
from reality_checks.data_warehouse.search import attempts_needed
from reality_checks.shared.resource_estimates import (
    PROFILES,
    HardwareProfile,
    LogicalCost,
    break_even,
    estimate,
    fit_costs,
    fit_swap_costs,
    improved,
    published_parameters,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from break_even import (
    CURVES,
    FITTED_BITS,
    FITTED_SWAP_BITS,
    SENSITIVITY,
    TABLE,
    build,
    reads,
    swap_cost,
    time_steps,
)
from where_search import ROOT, filter_cost

SIZES = [2**bits for bits in range(10, 61, 2)]


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/data-warehouse"))


@pytest.fixture(scope="module")
def results() -> dict[Path, list[dict[str, Any]]]:
    return build()


# --- Finding a break-even on made-up curves --------------------------------------------------------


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
    assert minimum_steps(2**40) == 22.5 * 2**20
    # Boyer et al. promise at most 4.5·√N steps on average when one row matches.
    assert known_match_steps(2**40) < unknown_match_steps(2**40, 1) < 4.5 * 2**20
    with pytest.raises(ValueError, match="four rows"):
        known_match_steps(2)
    with pytest.raises(ValueError, match="no matching row"):
        unknown_match_steps(16, 2)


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


def test_speed_up_needed_makes_the_two_level_at_the_deadline() -> None:
    speed, deadline = Speed("made up", 0.0, 1e9), 3600.0
    quantum = [math.sqrt(n) for n in SIZES]
    factor = speed_up_needed(deadline, speed, SIZES, quantum)
    assert factor == pytest.approx(math.sqrt(3.6e12) / 3600)
    # With that speed-up the break-even is the table DuckDB finishes exactly on the deadline.
    faster = [seconds / factor for seconds in quantum]
    found = break_even(SIZES, faster, [speed.seconds(n) for n in SIZES])
    assert found == pytest.approx(rows_within(speed, deadline), rel=1e-6)
    # Any less and the break-even comes too late.
    slower = [seconds / factor * 1.1 for seconds in quantum]
    late = break_even(SIZES, slower, [speed.seconds(n) for n in SIZES])
    assert late is not None
    assert late > rows_within(speed, deadline)


def test_no_speed_up_short_of_the_missing_factor_helps_if_quantum_grows_as_fast() -> None:
    quantum = [500 * ordinary(n) for n in SIZES]
    speed = Speed("made up", 0.0, 1e9)
    assert growth_power(SIZES, quantum) == pytest.approx(1)
    assert [speed_up_needed(t, speed, SIZES, quantum) for t in (10, 1e6)] == [
        pytest.approx(500)
    ] * 2
    for factor, expected in ((499, None), (501, SIZES[0])):
        found = break_even(SIZES, [q / factor for q in quantum], [ordinary(n) for n in SIZES])
        assert found == expected


def test_deadlines_and_sizes_must_make_sense() -> None:
    with pytest.raises(ValueError, match="cannot even start"):
        rows_within(Speed("made up", 5.0, 1e9), 0.001)
    with pytest.raises(ValueError, match="outside the sizes"):
        time_at(5, [10, 20], [1, 2])
    assert time_at(20, [10, 40], [1, 4]) == pytest.approx(2)


def test_reliability_needed_is_the_smallest_factor_that_is_enough() -> None:
    seconds = {1000: 5.0, 1: 13.0, 10: 11.0, 100: 9.0}
    assert reliability_needed(seconds, 13) == 1
    assert reliability_needed(seconds, 9) == 100
    assert reliability_needed(seconds, 4.9) is None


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
    chosen = reads(context)["select-swap"]
    direct = {k: swap_cost(context, 12, k) for k in range(8)}
    assert time_steps(chosen[2**12].step) == min(time_steps(cost) for cost in direct.values())
    ordinary_read = filter_cost(context, 12, False, True)
    assert chosen[2**12].step.ccz_gates < ordinary_read.ccz_gates / 4
    # Theory: about √(N ÷ value bits) rows in a block, and about √(N × value bits) gates each for
    # loading the blocks and for swapping.
    assert chosen[2**40].swap_bits == 17
    assert chosen[2**40].step.ccz_gates == pytest.approx(3 * 2**22 + 2 * 2**20, rel=0.001)


def test_swap_fit_refuses_too_few_sizes() -> None:
    with pytest.raises(ValueError, match="at least six"):
        fit_swap_costs({(2**b, 3): LogicalCost(1) for b in range(10, 13)})


# --- Results --------------------------------------------------------------------------------------


def committed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


@pytest.mark.parametrize("path", [CURVES, TABLE, SENSITIVITY], ids=lambda p: p.stem)
def test_results_reproduce_the_committed_csv(
    results: dict[Path, list[dict[str, Any]]], path: Path
) -> None:
    rebuilt = [{key: str(value) for key, value in row.items()} for row in results[path]]
    print(f"{path.name}: {len(rebuilt)} rows rebuilt")
    assert rebuilt == committed(path)
