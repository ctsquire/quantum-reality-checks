"""Check SQL COUNT by amplitude estimation and by sampling, and rebuild both results files."""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest
from qdk import Context
from scipy.stats import binom

from reality_checks.data_warehouse.count import (
    estimate_count,
    expected_sample_size,
    filter_calls,
    sample_count,
    sample_size,
)
from reality_checks.shared.amplitude_estimation import (
    CountGood,
    binomial_interval,
    estimate_amplitude,
)
from reality_checks.shared.resource_estimates import LogicalCost, sweep

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from count_estimation import (
    ALPHA,
    CASES,
    COUNTS,
    ESTIMATE_PRECISIONS,
    ESTIMATES,
    PRECISIONS,
    cost,
    logical_depth,
    measure,
)
from where_search import BOUND, ROOT, filter_cost


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/data-warehouse"))


@pytest.fixture(scope="module")
def counts() -> list[dict[str, Any]]:
    return measure()


@pytest.fixture(scope="module")
def estimates() -> list[dict[str, Any]]:
    return cost()


def as_text(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in record.items()} for record in records]


def committed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def assert_kept_promise(contained: int, runs: int) -> None:
    """At most 1 interval in 20 may miss, allowing for bad luck that strikes 1 time in 1,000."""
    assert runs - contained <= binom.ppf(0.999, runs, ALPHA), f"{contained} of {runs}"


def test_counts_reproduce_the_committed_csv(counts: list[dict[str, Any]]) -> None:
    assert as_text(counts) == committed(COUNTS)


def test_estimates_reproduce_the_committed_csv(estimates: list[dict[str, Any]]) -> None:
    assert as_text(estimates) == committed(ESTIMATES)


@pytest.mark.parametrize("method", ["quantum", "sampled"])
def test_interval_holds_the_true_count_as_often_as_stated(
    counts: list[dict[str, Any]], method: str
) -> None:
    assert [(r["rows"], r["exact_count"], r["target_precision"]) for r in counts] == [
        (*case, precision) for case in CASES for precision in PRECISIONS
    ]
    for record in counts:
        assert_kept_promise(record[f"{method}_runs_containing_truth"], record[f"{method}_runs"])
    contained = sum(record[f"{method}_runs_containing_truth"] for record in counts)
    runs = sum(record[f"{method}_runs"] for record in counts)
    print(f"{method}: {contained} of {runs} intervals contain the true count")
    assert_kept_promise(contained, runs)


def exact_shots(share: float, seed: int, failure: str = "never", rate: float = 0.0) -> CountGood:
    """Draw shots from the exact chance of a match, thousands of times faster than simulating.

    A failed shot gives a wrong answer. "up" and "down" always push the estimated share the same
    way, which is the worst that failures can do. Whether that takes a yes or a no depends on
    whether more matches would raise or lower the chance of a good result at that many steps.
    """
    generator = np.random.default_rng(seed)
    angle = math.asin(math.sqrt(share))

    def count_good(power: int, shots: int) -> int:
        turns = 2 * power + 1
        chance = math.sin(turns * angle) ** 2
        rising = math.sin(2 * turns * angle) > 0
        answer = {"never": chance, "no": 0, "yes": 1, "up": rising, "down": not rising}[failure]
        return int(generator.binomial(shots, chance + rate * (answer - chance)))

    return count_good


def intervals_holding(share: float, precision: float, runs: int, count_good: CountGood) -> int:
    results = [estimate_amplitude(count_good, precision, ALPHA) for _ in range(runs)]
    return sum(result.low <= share <= result.high for result in results)


@pytest.mark.parametrize("power", [1, 2, 3])
def test_simulated_shots_match_the_exact_chance(context: Context, power: int) -> None:
    """The tests below draw from sin²((2k + 1)θ), so check that the Q# circuit follows it."""
    context.set_quantum_seed(3)
    table, shots = [101, 5, 9, 200, 7, 1, 150, 3], 200
    good = context.code.RealityChecks.DataWarehouse.CountMatches(
        table, 8, BOUND, False, power, shots
    )
    chance = math.sin((2 * power + 1) * math.asin(math.sqrt(3 / 8))) ** 2
    print(f"{power} steps: {good} of {shots} matched, {chance * shots:.1f} expected")
    assert binom.ppf(0.0005, shots, chance) <= good <= binom.ppf(0.9995, shots, chance)


@pytest.mark.parametrize(("rows", "matches"), CASES)
@pytest.mark.parametrize("precision", PRECISIONS)
def test_interval_keeps_its_promise_over_many_runs(
    rows: int, matches: int, precision: float
) -> None:
    """The simulator allows only 8 runs per setting. Exact chances allow 2,000."""
    addresses, runs = 2 ** (rows - 1).bit_length(), 2000
    share, target = matches / addresses, precision * rows / addresses
    contained = intervals_holding(share, target, runs, exact_shots(share, seed=rows))
    print(f"{rows} rows, ±{precision:.0%}: {contained} of {runs} intervals hold the truth")
    assert contained / runs >= 1 - ALPHA


@pytest.mark.parametrize("failure", ["no", "yes", "up", "down"])
@pytest.mark.parametrize("share", [0.08, 0.1, 0.12])
def test_interval_survives_one_failed_shot_in_a_thousand(share: float, failure: str) -> None:
    """The cost estimates let each shot fail 1 time in 1,000. Test the finest target, ±0.1%."""
    runs = 1000
    noisy = exact_shots(share, seed=7, failure=failure, rate=0.001)
    contained = intervals_holding(share, 0.001, runs, noisy)
    print(f"share {share}, failures say {failure}: {contained} of {runs} intervals hold the truth")
    assert contained / runs >= 1 - ALPHA


def growth(records: list[dict[str, Any]], key: str) -> float:
    """The slope of a cost against precision on a log-log chart."""
    precisions = sorted({r["target_precision"] for r in records})
    means = [np.mean([r[key] for r in records if r["target_precision"] == p]) for p in precisions]
    return float(np.polyfit(np.log(precisions), np.log(means), 1)[0])


def test_quantum_cost_grows_more_slowly_with_precision_than_sampling(
    counts: list[dict[str, Any]], estimates: list[dict[str, Any]]
) -> None:
    assert {r["target_precision"] for r in estimates} == set(ESTIMATE_PRECISIONS)
    quantum, sampled = growth(estimates, "total_checks"), growth(estimates, "random_sample_rows")
    print(f"estimates: slope {quantum:.3f} for all quantum checks, {sampled:.3f} for sampled rows")
    # Theory says −1 and −2. The quantum checks are filter runs plus one look per measured row. A
    # full round of shots is needed at any precision, which flattens the slope, so allow the
    # ±0.25 that the shared tests allow.
    assert quantum == pytest.approx(-1, abs=0.25)
    assert sampled == pytest.approx(-2, abs=0.05)
    for rows, _ in CASES:
        calls = [r["mean_oracle_calls"] for r in counts if r["rows"] == rows]
        assert calls == sorted(calls), "A finer answer should cost more."


def test_oracle_calls_are_one_per_step() -> None:
    asked: list[tuple[int, int]] = []

    def ideal(power: int, shots: int) -> int:
        asked.append((power, shots))
        return round(shots * math.sin((2 * power + 1) * 0.6) ** 2)

    result = estimate_amplitude(ideal, 0.01)
    assert filter_calls(result) == sum(shots * power for power, shots in asked)
    assert result.oracle_calls == sum(shots * (2 * power + 1) for power, shots in asked)


def test_a_whole_run_agrees_with_one_long_circuit(
    context: Context, estimates: list[dict[str, Any]]
) -> None:
    """Size every shot as one long circuit that must not fail, using the estimator's own totals.

    The work must be identical. The only difference allowed is stronger error correction, which
    makes each time step longer in proportion to the code distance.
    """
    step = filter_cost(context, 12, False, whole_step=True)
    for precision in ESTIMATE_PRECISIONS:
        ours = [
            r
            for r in estimates
            if (r["loading"], r["rows"], r["target_precision"]) == ("costed", 4096, precision)
        ]
        strict = sweep({4096: step.repeated(ours[0]["oracle_calls"])})
        ratios = []
        for record, one_circuit in zip(ours, strict, strict=True):
            assert record["profile"] == one_circuit.profile
            assert record["t_count"] == one_circuit.t_count
            assert record["code_distance"] <= one_circuit.code_distance
            ratios.append(one_circuit.runtime_seconds / record["runtime_seconds"])
            assert ratios[-1] == pytest.approx(one_circuit.code_distance / record["code_distance"])
        print(f"±{precision:.1%}: {min(ratios):.2f} to {max(ratios):.2f} times as long")


def test_rotations_are_refused_rather_than_miscounted() -> None:
    with pytest.raises(ValueError, match="rotations"):
        logical_depth(LogicalCost(1, rotations=1))


def cost_of(estimates: list[dict[str, Any]], **wanted: object) -> dict[str, Any]:
    (record,) = [r for r in estimates if wanted.items() <= r.items()]
    return record


def test_free_reads_are_never_dearer(estimates: list[dict[str, Any]]) -> None:
    assert len(estimates) == 2 * 3 * 9 * 8  # loading, precision, table size, hardware profile
    for costed in (r for r in estimates if r["loading"] == "costed"):
        same = {key: costed[key] for key in ("rows", "target_precision", "profile")}
        free = cost_of(estimates, loading="free", **same)
        assert free["oracle_calls"] == costed["oracle_calls"]
        assert free["runtime_seconds"] < costed["runtime_seconds"]


@pytest.mark.parametrize(
    ("table", "expected"), [([5, 9, 2], 0), ([200, 101, 255], 3), ([1, 9, 8, 7], 0), ([101] * 4, 4)]
)
def test_none_or_all_matching(context: Context, table: list[int], expected: int) -> None:
    result = estimate_count(context, table, BOUND, 0.05)
    assert 0 <= result.low <= expected <= result.high <= len(table)
    assert result.low <= result.estimate <= result.high
    sampled = sample_count(table, BOUND, 50, Random(0))
    assert sampled.low <= expected == sampled.estimate <= sampled.high


@pytest.mark.parametrize(
    ("bound", "below", "expected"), [(5, True, 2), (5, False, 3), (0, True, 0)]
)
def test_table_that_is_not_a_power_of_two(
    context: Context, bound: int, below: bool, expected: int
) -> None:
    """Five rows use eight addresses. A spare one that matched would add up to three."""
    context.set_quantum_seed(5)
    table, precision = [9, 1, 12, 6, 3], 0.05
    result = estimate_count(context, table, bound, precision, below=below)
    assert result.low <= expected <= result.high
    # The precision is a share of the five real rows, not of the eight addresses.
    assert result.high - result.low <= 2 * precision * len(table)


@pytest.mark.parametrize("precision", [0.1, 0.02])
def test_sample_size_is_the_smallest_that_guarantees_the_precision(precision: float) -> None:
    def widest(rows: int) -> float:
        intervals = (binomial_interval(good, rows, ALPHA) for good in range(rows + 1))
        return max(high - low for low, high in intervals)

    needed = sample_size(precision, ALPHA)
    assert widest(needed) <= 2 * precision < widest(needed - 2)


def test_expected_sample_size_usually_reaches_the_precision() -> None:
    """The textbook size for a known share, checked against exact binomial chances."""
    share, precision = 0.1, 0.01
    needed = expected_sample_size(precision, share, ALPHA)
    assert needed == 3458  # 0.09 × (1.95996 / 0.01)², rounded up
    low, high = (binom.cdf(needed * (share + side), needed, share) for side in (-0.01, 0.01))
    assert high - low == pytest.approx(1 - ALPHA, abs=0.005)
    assert needed < sample_size(precision, ALPHA)
    for wrong in (0, 1):
        with pytest.raises(ValueError, match="share"):
            expected_sample_size(precision, wrong, ALPHA)


@pytest.mark.parametrize(
    ("table", "bound"), [([], 0), ([1], 0), ([1, -1], 0), ([1, 2], -1), ([1, 2**62], 0)]
)
def test_rejects_invalid_tables(context: Context, table: list[int], bound: int) -> None:
    with pytest.raises(ValueError, match=r"two rows|unsigned"):
        estimate_count(context, table, bound, 0.1)


@pytest.mark.parametrize(("precision", "alpha"), [(0, 0.05), (0.5, 0.05), (0.1, 0), (0.1, 1)])
def test_rejects_invalid_promises(context: Context, precision: float, alpha: float) -> None:
    # Five rows on eight addresses: ±0.5 of the rows is a smaller share of the addresses.
    with pytest.raises(ValueError, match=r"precision|Alpha"):
        estimate_count(context, [1, 2, 3, 4, 5], 2, precision, alpha=alpha)
    with pytest.raises(ValueError, match=r"precision|Alpha"):
        sample_size(precision, alpha)
    with pytest.raises(ValueError, match=r"precision|Alpha"):
        expected_sample_size(precision, 0.1, alpha)


@pytest.mark.parametrize(
    ("table", "rows_read", "alpha"), [([], 5, 0.05), ([1, 2], 0, 0.05), ([1, 2], 5, 1)]
)
def test_rejects_invalid_samples(table: list[int], rows_read: int, alpha: float) -> None:
    with pytest.raises(ValueError, match=r"sample|Alpha"):
        sample_count(table, 1, rows_read, Random(0), alpha=alpha)
