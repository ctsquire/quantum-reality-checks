"""Run ``SELECT COUNT(*) FROM t WHERE amount > :bound`` as amplitude estimation, or by sampling.

A superposition of every row number has a "good" share equal to the share of rows that match, so
the shared amplitude estimation turns the quantum WHERE filter into a count. The rival is a random
sample of rows, given an exact interval from the same formula.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from random import Random

from qdk import Context
from scipy.stats import norm

from reality_checks.data_warehouse.search import padded_table
from reality_checks.shared.amplitude_estimation import (
    AmplitudeEstimate,
    binomial_interval,
    estimate_amplitude,
)


@dataclass(frozen=True)
class QuantumCount:
    """An estimated count, its confidence interval and the quantum work it took."""

    estimate: float
    low: float
    high: float
    #: Times the filter oracle ran. Each one reads the whole table and then clears the read.
    oracle_calls: int
    #: Times the circuit was run and measured. Each measured row gets one ordinary check.
    shots: int
    #: The most Grover steps in one shot.
    largest_power: int


@dataclass(frozen=True)
class SampledCount:
    """An estimated count, its confidence interval and the rows looked at."""

    estimate: float
    low: float
    high: float
    rows_read: int


def filter_calls(result: AmplitudeEstimate) -> int:
    """How often the filter oracle ran, which is not what ``AmplitudeEstimate`` counts.

    A shot with k Grover steps prepares the state 2k + 1 times, and that is the shared module's
    count. Here the preparation only puts the row numbers in superposition and never reads the
    table. The read is inside the filter oracle, which runs once per step: k times. The row that is
    measured then gets an ordinary check. Over all shots that is (preparations - shots)/2.
    """
    return (result.oracle_calls - result.shots) // 2


def estimate_count(
    context: Context,
    table: Sequence[int],
    bound: int,
    precision: float,
    *,
    below: bool = False,
    alpha: float = 0.05,
) -> QuantumCount:
    """Estimate how many values are above ``bound`` (or below it).

    ``precision`` is a share of the table's rows: 0.01 means the interval is at most ±1% of the
    rows, whatever the count is. The interval should contain the true count with probability at
    least ``1 - alpha``. Values are unsigned. Load ``quantum/data-warehouse`` into ``context``.
    """
    if not 0 < precision < 0.5:
        raise ValueError("The precision must be between 0 and 0.5.")
    # The circuit measures a share of every address, spare ones included. The bound never passes
    # its own filter, so spare addresses add nothing to the count but do dilute the share.
    values, width = padded_table(table, bound)
    size = len(values)
    count_matches = context.code.RealityChecks.DataWarehouse.CountMatches
    result = estimate_amplitude(
        partial(count_matches, values, width, bound, below), precision * len(table) / size, alpha
    )
    # The interval may stretch over spare addresses, but the count cannot exceed the table.
    estimate, low, high = (
        min(share * size, float(len(table))) for share in (result.estimate, result.low, result.high)
    )
    return QuantumCount(
        estimate, low, high, filter_calls(result), result.shots, result.largest_power
    )


def sample_size(precision: float, alpha: float = 0.05) -> int:
    """Random rows that guarantee an interval of at most ±``precision``, whatever the answer is.

    The interval is widest when half the sample matches. The size of the table does not appear:
    a sample's precision depends on how many rows it holds, not on how many it leaves out.
    """
    if not 0 < precision < 0.5:
        raise ValueError("The precision must be between 0 and 0.5.")
    if not 0 < alpha < 1:
        raise ValueError("Alpha must be between 0 and 1.")

    def narrow_enough(pairs: int) -> bool:
        low, high = binomial_interval(pairs, 2 * pairs, alpha)
        return high - low <= 2 * precision

    too_few, enough = 0, 1
    while not narrow_enough(enough):
        too_few, enough = enough, 2 * enough
    while enough - too_few > 1:
        middle = (too_few + enough) // 2
        too_few, enough = (too_few, middle) if narrow_enough(middle) else (middle, enough)
    return 2 * enough


def expected_sample_size(precision: float, share: float, alpha: float = 0.05) -> int:
    """Random rows that usually give ±``precision`` when about ``share`` of the rows match.

    This is the textbook formula, and the fair rival to an *average* quantum run at that share. It
    promises less than ``sample_size``. The share is not known in advance, but a small first sample
    gives a good enough guess to get close to this size.
    """
    if not 0 < precision < 0.5:
        raise ValueError("The precision must be between 0 and 0.5.")
    if not 0 < share < 1:
        raise ValueError("The share must be between 0 and 1.")
    if not 0 < alpha < 1:
        raise ValueError("Alpha must be between 0 and 1.")
    z = float(norm.ppf(1 - alpha / 2))
    return math.ceil(share * (1 - share) * (z / precision) ** 2)


def sample_count(
    table: Sequence[int],
    bound: int,
    rows_read: int,
    random: Random,
    *,
    below: bool = False,
    alpha: float = 0.05,
) -> SampledCount:
    """Estimate the same count from ``rows_read`` random rows, using an exact interval.

    Rows are drawn with replacement, so one row can be read twice. That makes the interval exact
    for any table, but on a small table it wastes reads that an ordinary count would not.
    """
    if not table:
        raise ValueError("A sample needs at least one row to draw from.")
    if rows_read < 1:
        raise ValueError("A sample needs at least one row.")
    if not 0 < alpha < 1:
        raise ValueError("Alpha must be between 0 and 1.")
    drawn = random.choices(table, k=rows_read)
    good = sum(value < bound if below else value > bound for value in drawn)
    low, high = binomial_interval(good, rows_read, alpha)
    rows = len(table)
    return SampledCount(good / rows_read * rows, low * rows, high * rows, rows_read)
