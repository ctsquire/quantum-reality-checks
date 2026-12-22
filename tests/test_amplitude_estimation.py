"""Check the estimator's arithmetic, then its accuracy and cost against the Q# simulator."""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from reality_checks.shared.amplitude_estimation import (
    Round,
    binomial_interval,
    estimate_amplitude,
    largest_angle_error,
    next_round,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from amplitude_estimation_accuracy import ALPHA, PRECISIONS, RESULTS, SHARES, sweep

Records = list[dict[str, str | int | float]]


@pytest.fixture(scope="module")
def records() -> Records:
    return sweep()


def test_binomial_interval_matches_published_values() -> None:
    # Clopper–Pearson 95% interval for 10 successes in 100 trials, and the closed form at 0.
    assert binomial_interval(10, 100, 0.05) == pytest.approx((0.0490, 0.1762), abs=1e-4)
    low, high = binomial_interval(0, 100, 0.05)
    assert low == 0
    assert high == pytest.approx(1 - 0.025 ** (1 / 100))
    assert binomial_interval(100, 100, 0.05) == pytest.approx((1 - high, 1.0))


@pytest.mark.parametrize("centre", [0.03, 0.11, 0.125, 0.2, 0.24])
def test_next_round_stays_in_one_half_circle(centre: float) -> None:
    start = Round(power=0, turns=0, upper=True)
    chosen = next_round(start, centre - 0.002, centre + 0.002)
    assert chosen.power > 0
    factor = 4 * chosen.power + 2
    half = chosen.turns + (0 if chosen.upper else 0.5)
    assert half <= factor * (centre - 0.002)
    assert factor * (centre + 0.002) <= half + 0.5


def test_next_round_keeps_the_current_power_when_nothing_larger_fits() -> None:
    start = Round(power=0, turns=0, upper=True)
    assert next_round(start, 0.0, 0.25) == start


@pytest.mark.parametrize("share", [0.0, 1.0])
def test_certain_answers(share: float) -> None:
    result = estimate_amplitude(lambda power, shots: round(share * shots), 0.01)
    assert result.low <= share <= result.high
    assert result.high - result.low <= 0.02


def test_oracle_calls_count_every_state_preparation() -> None:
    asked: list[tuple[int, int]] = []
    angle = math.asin(math.sqrt(0.3))

    def ideal(power: int, shots: int) -> int:
        asked.append((power, shots))
        return round(shots * math.sin((2 * power + 1) * angle) ** 2)

    result = estimate_amplitude(ideal, 0.01)
    assert result.oracle_calls == sum(shots * (2 * power + 1) for power, shots in asked)
    assert result.shots == sum(shots for _, shots in asked)
    assert result.largest_power == max(power for power, _ in asked)


@pytest.mark.parametrize(
    ("epsilon", "alpha", "shots"), [(0, 0.05, 100), (0.5, 0.05, 100), (0.1, 1, 100), (0.1, 0.05, 0)]
)
def test_rejects_invalid_settings(epsilon: float, alpha: float, shots: int) -> None:
    with pytest.raises(ValueError, match=r"precision|Alpha|shot"):
        estimate_amplitude(lambda power, shots: 0, epsilon, alpha, shots)


def test_shots_shrink_once_a_full_round_would_overshoot() -> None:
    asked: list[tuple[int, int]] = []

    def ideal(power: int, shots: int) -> int:
        asked.append((power, shots))
        return round(shots * math.sin((2 * power + 1) * 0.6) ** 2)

    estimate_amplitude(ideal, 0.01)
    round_alpha = 0.05 / 6  # six possible rounds at this precision
    limit = math.ceil(largest_angle_error(100, round_alpha) / 0.01)
    assert {shots for power, shots in asked if 4 * power + 2 <= limit} == {100}
    late = [shots for power, shots in asked if 4 * power + 2 > limit]
    assert late
    assert max(late) <= 10


@pytest.mark.parametrize("reported", [-1, 101])
def test_rejects_impossible_counts(reported: int) -> None:
    with pytest.raises(ValueError, match="good results"):
        estimate_amplitude(lambda power, shots: reported, 0.01)


def test_sweep_reproduces_the_committed_csv(records: Records) -> None:
    with RESULTS.open(encoding="utf-8", newline="") as source:
        assert list(csv.DictReader(source)) == [
            {key: str(value) for key, value in row.items()} for row in records
        ]


@pytest.mark.parametrize("share", SHARES)
def test_interval_contains_the_truth_as_often_as_stated(records: Records, share: float) -> None:
    rows = [row for row in records if row["true_share"] == share]
    runs = sum(int(row["runs"]) for row in rows)
    contained = sum(int(row["runs_containing_truth"]) for row in rows)
    print(f"share {share}: {contained} of {runs} intervals contain the truth")
    assert runs == 200
    assert contained / runs >= 1 - ALPHA


def test_cost_grows_like_one_over_precision(records: Records) -> None:
    means = [
        np.mean([float(r["mean_oracle_calls"]) for r in records if r["target_precision"] == e])
        for e in PRECISIONS
    ]
    slope = float(np.polyfit(np.log(PRECISIONS), np.log(means), 1)[0])
    print(f"log-log slope of oracle calls against precision: {slope:.3f}")
    # Random sampling has slope −2. The method carries a small log factor, so allow ±0.25.
    assert slope == pytest.approx(-1, abs=0.25)
