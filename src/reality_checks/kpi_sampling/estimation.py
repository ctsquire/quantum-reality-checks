"""Run amplitude estimation at targets too fine to simulate a table, and measure what it does.

The method's choices depend only on the measured yes-or-no results. With k Grover steps, each of
those is a yes with chance sin²((2k + 1)θ), where sin²θ is the true rate. Drawing results from that
exact chance is therefore the same as simulating the circuit, and quick enough for thousands of
runs. ``scripts/kpi_sampling.py`` also runs the real Q# circuit at every target, as a check.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from reality_checks.data_warehouse.count import filter_calls
from reality_checks.shared.amplitude_estimation import (
    AmplitudeEstimate,
    CountGood,
    estimate_amplitude,
)

ALPHA = 0.05


def exact_chances(rate: float, random: np.random.Generator, failed_shots: float = 0.0) -> CountGood:
    """Results drawn from the exact chance of a yes.

    ``failed_shots`` is the chance that a shot is ruined by a hardware error. Every ruined shot
    says yes, the worst case, because errors that all push the same way do the most harm.
    """
    if not 0 < rate < 1 or not 0 <= failed_shots < 1:
        raise ValueError("The rate must be between 0 and 1, and so must the chance of failure.")
    angle = math.asin(math.sqrt(rate))

    def count_good(power: int, shots: int) -> int:
        chance = math.sin((2 * power + 1) * angle) ** 2
        return int(random.binomial(shots, chance + failed_shots * (1 - chance)))

    return count_good


@dataclass(frozen=True)
class Work:
    """What many runs of amplitude estimation at one target used, and how often they were right."""

    runs: int
    #: Averages over the runs, rounded up. Each Grover step runs the filter, and so reads the whole
    #: table, once. Each shot then gives one row, which still has to be looked up.
    grover_steps: int
    shots: int
    #: The most steps that any run put in one shot.
    longest_shot_steps: int
    #: Runs whose range held the true rate.
    right: int
    #: The widest half-range, which must not be more than the target.
    widest: float
    #: Shots come in batches, and only the next batch has to wait for the last one's results. With a
    #: machine for each shot of a batch, a run takes this many steps in a row, in this many batches.
    steps_in_a_row: float
    batches: float
    largest_batch: int

    @classmethod
    def of(
        cls, results: list[AmplitudeEstimate], rate: float, batches: list[tuple[int, int]]
    ) -> Work:
        """Summarise the runs. ``batches`` has the steps and shots of every batch they ran."""
        runs = len(results)
        return cls(
            runs,
            math.ceil(sum(filter_calls(result) for result in results) / runs),
            math.ceil(sum(result.shots for result in results) / runs),
            max(result.largest_power for result in results),
            sum(result.low <= rate <= result.high for result in results),
            max(result.high - result.low for result in results) / 2,
            sum(steps for steps, _ in batches) / runs,
            len(batches) / runs,
            max(shots for _, shots in batches),
        )


def measure_work(count_good: CountGood, rate: float, precision: float, runs: int) -> Work:
    """Run the method ``runs`` times at one target."""
    batches: list[tuple[int, int]] = []

    def noted(power: int, shots: int) -> int:
        batches.append((power, shots))
        return count_good(power, shots)

    results = [estimate_amplitude(noted, precision, ALPHA) for _ in range(runs)]
    return Work.of(results, rate, batches)
