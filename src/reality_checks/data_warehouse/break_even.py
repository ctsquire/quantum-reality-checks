"""Compare whole quantum runs with measured DuckDB times, and find where quantum would win.

This module holds the arithmetic: how many Grover steps each query needs on tables far too big to
simulate, how long the ordinary computer takes, and how much better quantum hardware would have to
be. ``scripts/break_even.py`` feeds it the circuit counts and writes the results.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from reality_checks.data_warehouse.classical import Speed, Timing, fit_speed
from reality_checks.data_warehouse.search import GROWTH, attempts_needed

#: The slowest of three GitHub runners took this many times as long as the fastest, at 100 million
#: rows. The biggest gap was for MIN on skewed amounts: 42.6 ms (run 50970041019) against 25.2 ms
#: (run 50970076706). The third was run 50968916181. The committed speeds are the fastest runner's.
RUNNER_SPREAD = 1.7

# --- Grover steps in a whole run ------------------------------------------------------------------


def known_match_steps(rows: int) -> int:
    """Steps to find the one matching row when it is known that exactly one matches: ⌊(π/4)·√N⌋."""
    if rows < 4:
        raise ValueError("Use at least four rows.")
    return math.floor(math.pi / 4 * math.sqrt(rows))


def minimum_steps(rows: int) -> int:
    """The leading term of Dürr & Høyer's budget, 22.5·√N: a proven upper bound, not an average."""
    return math.ceil(22.5 * math.sqrt(rows))


#: Up to this many matching rows are checked one by one on tables too big to check every number.
_CHECKED_MATCHES = 4096


def _step_choices(rows: int, attempts: int) -> list[int]:
    """How many numbers of steps each attempt picks from, as in ``search.find_match``."""
    choices, limit = [], 1.0
    for _ in range(attempts):
        choices.append(math.ceil(limit))
        limit = min(GROWTH * limit, math.sqrt(rows))
    return choices


def _success(choices: int, matches: int, rows: int) -> float:
    """The chance that one attempt finds a match (Boyer et al., Lemma 2)."""
    angle = math.asin(math.sqrt(matches / rows))
    return 0.5 - math.sin(4 * choices * angle) / (4 * choices * math.sin(2 * angle))


def attempts_on_a_large_table(rows: int, miss_chance: float = 0.01) -> int:
    """``search.attempts_needed`` for tables too big to try every possible number of matches.

    The fewest matches are the hardest to find, so those are checked one by one. For more matches,
    an attempt succeeds at least 1 time in 4 once it picks from at least 1/sin(2θ) numbers of steps,
    where sin²θ is the share that match (Boyer et al., Lemma 2). If more than half match, that holds
    for every attempt. Enough such attempts make a miss unlikely for any number of matches, and this
    raises ``ArithmeticError`` if there are not enough.
    """
    if rows <= _CHECKED_MATCHES:
        return attempts_needed(rows, miss_chance)
    if not 0 < miss_chance < 1:
        raise ValueError("The chance of a miss must be between 0 and 1.")
    angles = np.arcsin(np.sqrt(np.arange(1, _CHECKED_MATCHES + 1) / rows))
    missed = np.ones(_CHECKED_MATCHES)
    attempts, limit = 0, 1.0
    while missed.max() > miss_chance:
        choices = math.ceil(limit)
        missed *= 0.5 + np.sin(4 * choices * angles) / (4 * choices * np.sin(2 * angles))
        attempts += 1
        limit = min(GROWTH * limit, math.sqrt(rows))
    angle = math.asin(math.sqrt((_CHECKED_MATCHES + 1) / rows))
    good = sum(choices >= 1 / math.sin(2 * angle) for choices in _step_choices(rows, attempts))
    if 0.75**good > miss_chance:
        raise ArithmeticError("Some number of matches may be missed too often.")
    return attempts


def unknown_match_steps(rows: int, matches: int, miss_chance: float = 0.01) -> int:
    """Average steps used by ``search.find_match``, which does not know how many rows match.

    With no match it runs every attempt before giving up. With one it usually stops earlier.
    """
    if matches not in (0, 1):
        raise ValueError("Give no matching row or one.")
    still_running, steps = 1.0, 0.0
    for choices in _step_choices(rows, attempts_on_a_large_table(rows, miss_chance)):
        steps += still_running * (choices - 1) / 2
        if matches:
            still_running *= 1 - _success(choices, matches, rows)
    return math.ceil(steps)


# --- Reading times between table sizes ------------------------------------------------------------


def time_at(rows: float, sizes: Sequence[int], seconds: Sequence[float]) -> float:
    """Read a time off straight lines between the sizes on a log-log chart."""
    if not sizes[0] <= rows <= sizes[-1]:
        raise ValueError(f"{rows:.3g} rows is outside the sizes estimated.")
    return float(np.exp(np.interp(math.log(rows), np.log(sizes), np.log(seconds))))


class Timed(Protocol):
    """Anything that can say how long a table of a given size takes."""

    def seconds(self, rows: int) -> float: ...


@dataclass(frozen=True)
class SampleOrCount:
    """An estimated count from random rows, or an exact count when that is quicker.

    A sample cannot be worth more than the table: on a small one, counting every row costs less.
    """

    sample: Speed
    count: Speed

    def seconds(self, rows: int) -> float:
        """The time of whichever is quicker at this table size."""
        return min(self.sample.seconds(rows), self.count.seconds(rows))


@dataclass(frozen=True)
class Classical:
    """How long the ordinary computer takes, at the fast and slow ends of the plausible range."""

    fast: Timed
    slow: Timed


@dataclass(frozen=True)
class Scan(Classical):
    """A query that looks at every row, as the fastest and slowest GitHub runners would run it."""

    fast: Speed
    slow: Speed

    @classmethod
    def of(cls, timings: Sequence[Timing]) -> Scan:
        speed = fit_speed(timings)
        return cls(speed, _slower(speed))


def sample_or_count(count: Sequence[Timing], sample: Sequence[Timing]) -> Classical:
    """The best ordinary way to estimate a count.

    The rows a sample needs do not depend on the table, so the fast end holds the time measured on
    the biggest table. DuckDB's own sampler crept up with the table, so the slow end lets it keep
    growing at the rate measured.
    """
    exact, largest = Scan.of(count), max(sample, key=lambda timing: timing.rows)
    return Classical(
        SampleOrCount(Speed(largest.query, largest.median_ms, math.inf), exact.fast),
        SampleOrCount(_slower(fit_speed(sample)), exact.slow),
    )


def _slower(speed: Speed) -> Speed:
    return Speed(
        speed.query, speed.overhead_ms * RUNNER_SPREAD, speed.rows_per_second / RUNNER_SPREAD
    )


# --- What would have to change? -------------------------------------------------------------------


def rows_within(speed: Speed, seconds: float) -> float:
    """The biggest table the ordinary computer finishes in the time given."""
    rows = (seconds - speed.overhead_ms / 1000) * speed.rows_per_second
    if rows <= 0:
        raise ValueError("The ordinary computer cannot even start in that time.")
    return rows


def speed_up_needed(
    deadline_seconds: float, speed: Speed, sizes: Sequence[int], quantum_seconds: Sequence[float]
) -> float:
    """How many times faster quantum must be to break even on a run that meets the deadline.

    A break-even is a table on which both computers take the same time. That time is within the
    deadline only if the ordinary computer finishes the table within it, which caps the table's
    size. If quantum's time grows more slowly than the number of rows, its best chance is the
    biggest table allowed, so the answer is its time on that table divided by the deadline. Below 1
    means a break-even within the deadline exists already.

    If quantum's time grows as fast as the number of rows, or faster, the answer is only the gap on
    that one table. Closing it would not make quantum pull ahead on bigger ones.
    """
    rows = rows_within(speed, deadline_seconds)
    return time_at(rows, sizes, quantum_seconds) / deadline_seconds


def reliability_needed(seconds: Mapping[int, float], limit: float) -> int | None:
    """The smallest factor tried that fits a run in the limit when errors are that many times rarer.

    ``seconds`` gives the run time for each factor. Fewer errors allow lighter error correction,
    which is quicker, but only down to none at all. ``None`` means that no factor tried is enough.
    """
    return min((factor for factor, time in seconds.items() if time <= limit), default=None)


def growth_power(sizes: Sequence[int], seconds: Sequence[float]) -> float:
    """The power of the table size that time grows with. At 1, twice the rows take twice as long."""
    return math.log(seconds[-1] / seconds[0]) / math.log(sizes[-1] / sizes[0])
