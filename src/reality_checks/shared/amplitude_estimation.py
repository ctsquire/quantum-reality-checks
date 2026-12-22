"""Estimate a proportion with Iterative Amplitude Estimation (IAE).

**Amplitude estimation** answers "what share of this quantum state is good?", for example the
share of table rows that match a filter. Random sampling needs about 1/ε² looks to be within ε.
Amplitude estimation needs about 1/ε, by repeating a *Grover step* that magnifies small
differences before measuring.

This is the method of Grinko, Gacon, Zoufal & Woerner (2021), npj Quantum Information 7:52,
https://arxiv.org/abs/1912.05559. It needs no quantum Fourier transform. The Q# circuit is in
``quantum/shared/src/AmplitudeEstimation.qs``; this module chooses how many Grover steps to run
next and turns the measured counts into a confidence interval.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

from scipy.stats import beta

#: Runs the circuit with ``power`` Grover steps ``shots`` times and returns the good results.
CountGood = Callable[[int, int], int]


@dataclass(frozen=True)
class AmplitudeEstimate:
    """The estimated share, its confidence interval and what it cost."""

    estimate: float
    low: float
    high: float
    shots: int
    #: Uses of the state preparation, forwards or backwards: 2k + 1 for a shot with k steps.
    #: Each one reads the whole table when the preparation contains a table lookup.
    oracle_calls: int
    #: The most Grover steps in one shot, which sets how long a single run must stay error-free.
    largest_power: int


def binomial_interval(good: int, shots: int, alpha: float) -> tuple[float, float]:
    """Exact (Clopper–Pearson) interval for a proportion, missing at most ``alpha`` of the time."""
    low = 0.0 if good == 0 else float(beta.ppf(alpha / 2, good, shots - good + 1))
    high = 1.0 if good == shots else float(beta.ppf(1 - alpha / 2, good + 1, shots - good))
    return low, high


def scaled_angle(share: float) -> float:
    """The angle, between 0 and π, at which the chance of a good result is ``share``."""
    return math.acos(1 - 2 * share)


@cache  # slow, and every run at one precision asks for the same answer
def largest_angle_error(shots: int, alpha: float) -> float:
    """The worst half-width of the scaled angle that ``shots`` shots can leave (L_max)."""
    intervals = (binomial_interval(good, shots, alpha) for good in range(shots + 1))
    return max(scaled_angle(high) - scaled_angle(low) for low, high in intervals) / 2


@dataclass(frozen=True)
class Round:
    """How many Grover steps to run, and where on the circle the scaled angle must lie."""

    power: int
    turns: int  # whole turns completed by the scaled angle
    upper: bool  # True for the first half of the current turn, False for the second


def next_round(current: Round, low: float, high: float) -> Round:
    """Find the largest useful number of Grover steps, or keep the current one.

    ``low`` and ``high`` bound the angle θ as a fraction of a full turn, where the share is
    sin²(2πθ). With k steps the chance of a good result depends on Kθ, where K = 4k + 2. One
    result fits two angles, mirrored in the top and bottom half of the circle, so a k is only
    useful if the whole scaled interval lies in one half.
    """
    factor = int(1 / (2 * (high - low)))
    factor -= (factor - 2) % 4
    while factor >= 2 * (4 * current.power + 2):
        turns = math.floor(factor * low)
        start, end = factor * low - turns, factor * high - turns
        if end <= 0.5:
            return Round((factor - 2) // 4, turns, upper=True)
        if start >= 0.5 and end <= 1:
            return Round((factor - 2) // 4, turns, upper=False)
        factor -= 4
    return current


def estimate_amplitude(
    count_good: CountGood, epsilon: float, alpha: float = 0.05, shots_per_round: int = 100
) -> AmplitudeEstimate:
    """Estimate a share to within ``epsilon``, with confidence ``1 - alpha``.

    The final interval is at most ``2 * epsilon`` wide. ``alpha`` is shared equally between the
    largest possible number of rounds, as in the paper. A round may look at its growing pile of
    shots more than once, which that split does not strictly allow for, so the committed results
    also measure how often the interval really contains the answer.
    """
    if not 0 < epsilon < 0.5:
        raise ValueError("The precision must be between 0 and 0.5.")
    if not 0 < alpha < 1:
        raise ValueError("Alpha must be between 0 and 1.")
    if shots_per_round < 1:
        raise ValueError("Each round needs at least one shot.")

    round_alpha = alpha / (int(math.log2(math.pi / (8 * epsilon))) + 1)
    # Beyond this scale, a full round is certain to beat the target, so shorter ones are enough.
    enough_scale = largest_angle_error(shots_per_round, round_alpha) / epsilon
    low, high = 0.0, 0.25
    current = Round(power=0, turns=0, upper=True)
    round_good = round_shots = 0
    shots = oracle_calls = 0

    while high - low > epsilon / math.pi:
        following = next_round(current, low, high)
        if following != current:
            current, round_good, round_shots = following, 0, 0
        factor = 4 * current.power + 2
        batch = shots_per_round
        if factor > math.ceil(enough_scale):  # the paper's "no-overshooting" rule
            batch = math.ceil(shots_per_round * enough_scale / factor / 10)
        good = count_good(current.power, batch)
        if not 0 <= good <= batch:
            raise ValueError(f"The circuit reported {good} good results from {batch} shots.")
        round_good += good
        round_shots += batch
        shots += batch
        oracle_calls += batch * (2 * current.power + 1)

        share_low, share_high = binomial_interval(round_good, round_shots, round_alpha)
        angle_low = scaled_angle(share_low) / (2 * math.pi)
        angle_high = scaled_angle(share_high) / (2 * math.pi)
        if not current.upper:
            angle_low, angle_high = 1 - angle_high, 1 - angle_low
        low, high = (current.turns + angle_low) / factor, (current.turns + angle_high) / factor

    share_low, share_high = (math.sin(2 * math.pi * angle) ** 2 for angle in (low, high))
    return AmplitudeEstimate(
        estimate=(share_low + share_high) / 2,
        low=share_low,
        high=share_high,
        shots=shots,
        oracle_calls=oracle_calls,
        largest_power=current.power,
    )
