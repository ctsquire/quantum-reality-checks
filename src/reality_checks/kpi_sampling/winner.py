"""Decide which computer estimates a KPI first, at each table size and precision."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from reality_checks.data_warehouse.break_even import RUNNER_SPREAD
from reality_checks.data_warehouse.classical import Speed, Timing, fit_speed

SAMPLE, COUNT, QUANTUM = "sample", "exact count", "quantum"


@dataclass(frozen=True)
class SamplingSpeed:
    """How long the ordinary computer takes to sample some rows of a table."""

    #: Seconds for the smallest sample timed, whatever the table.
    fixed: float
    #: Extra seconds for each row in the table, sampled or not.
    per_table_row: float
    #: Extra seconds for each sampled row beyond the smallest sample timed.
    per_sampled_row: float
    #: The smallest sample timed. Smaller ones are charged the same.
    smallest: int

    def seconds(self, rows: int, sample_rows: int) -> float:
        """The time to sample ``sample_rows`` out of ``rows``."""
        return (
            self.fixed
            + self.per_table_row * rows
            + self.per_sampled_row * max(0, sample_rows - self.smallest)
        )

    def slower(self) -> SamplingSpeed:
        """The same on the slowest machine measured."""
        return replace(
            self,
            fixed=self.fixed * RUNNER_SPREAD,
            per_table_row=self.per_table_row * RUNNER_SPREAD,
            per_sampled_row=self.per_sampled_row * RUNNER_SPREAD,
        )


def fit_sampling(
    small: Sequence[Timing], large: Sequence[Timing], *, grows: bool = True
) -> SamplingSpeed:
    """Fit a sampler's speed to timings of a small and a large sample, each on several tables.

    The cost of a sampled row comes from the two sample sizes on the biggest table they share. The
    cost of a bigger table comes from the small sample on its two biggest tables. With ``grows``
    false, a bigger table costs nothing extra and the time on the biggest table timed is kept.
    """
    table = max({t.rows for t in small} & {t.rows for t in large})
    (few,), (many,) = ([t for t in group if t.rows == table] for group in (small, large))
    if not few.sample_rows or not many.sample_rows or few.sample_rows >= many.sample_rows:
        raise ValueError("Give timings of a smaller sample, then of a larger one.")
    per_row = (many.median_ms - few.median_ms) / 1000 / (many.sample_rows - few.sample_rows)
    if per_row <= 0:
        raise ValueError("The timings do not grow with the sample.")
    if not grows:
        return SamplingSpeed(few.median_ms / 1000, 0.0, per_row, few.sample_rows)
    growth = fit_speed(small)
    return SamplingSpeed(
        growth.overhead_ms / 1000, 1 / growth.rows_per_second, per_row, few.sample_rows
    )


@dataclass(frozen=True)
class Ordinary:
    """An ordinary computer that can sample a table or count all of it."""

    sampling: SamplingSpeed
    count: Speed

    def best(self, rows: int, sample_rows: int) -> tuple[str, float]:
        """The quicker method and its time. A sample as big as the table is just a slow count."""
        counting = self.count.seconds(rows)
        if sample_rows >= rows:
            return COUNT, counting
        sampling = self.sampling.seconds(rows, sample_rows)
        return (SAMPLE, sampling) if sampling < counting else (COUNT, counting)

    def winner(self, rows: int, sample_rows: int, quantum_seconds: float) -> str:
        """Which of the three answers first. A tie goes to the ordinary computer."""
        method, seconds = self.best(rows, sample_rows)
        return QUANTUM if quantum_seconds < seconds else method

    def slower(self) -> Ordinary:
        """The same on the slowest machine measured."""
        return Ordinary(
            self.sampling.slower(),
            Speed(
                self.count.query,
                self.count.overhead_ms * RUNNER_SPREAD,
                self.count.rows_per_second / RUNNER_SPREAD,
            ),
        )


@dataclass(frozen=True)
class Win:
    """A run of table sizes over which quantum is quicker."""

    first: float
    #: ``None`` if quantum is still ahead on the biggest table checked.
    last: float | None


def quantum_wins(
    rows: Sequence[int], quantum: Sequence[float], ordinary: Sequence[float]
) -> list[Win]:
    """Every stretch of table sizes where quantum is quicker. A tie goes to the ordinary computer.

    Between the sizes given, times are read off straight lines on a log-log chart. If quantum is
    already ahead on the smallest table, the stretch starts there.
    """
    if not len(rows) == len(quantum) == len(ordinary) > 0:
        raise ValueError("Give one quantum and one ordinary time per table size.")
    gaps = [math.log(q / c) for q, c in zip(quantum, ordinary, strict=True)]

    def crossing(after: int) -> float:
        before = after - 1
        low, high = math.log(rows[before]), math.log(rows[after])
        return math.exp(low + (high - low) * gaps[before] / (gaps[before] - gaps[after]))

    wins: list[Win] = []
    start: float | None = None
    for index, gap in enumerate(gaps):
        if gap < 0 and start is None:
            start = crossing(index) if index else float(rows[0])
        elif gap >= 0 and start is not None:
            wins.append(Win(start, crossing(index)))
            start = None
    if start is not None:
        wins.append(Win(start, None))
    return wins
