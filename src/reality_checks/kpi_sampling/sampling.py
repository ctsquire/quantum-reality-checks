"""Draw ordinary samples from made-up KPI tables, to check what a sample really delivers.

The KPI is a conversion rate near 12%: the share of visits that ended in a sale. Every precision is
in **absolute** terms, as a share of all rows. A target of 0.01 on a rate of 12% means 11% to 13%.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

RATE = 0.12
#: DuckDB's block sampler keeps or skips this many neighbouring rows at a time.
BLOCK_ROWS = 2048


@dataclass(frozen=True)
class Segment:
    """A group of visits that convert at their own rate."""

    share: float
    rate: float


#: Three ways to split the same visits into groups. The overall rate is 12% in each.
SEGMENTS: dict[str, tuple[Segment, ...]] = {
    "similar groups": (Segment(0.6, 0.11), Segment(0.3, 0.13), Segment(0.1, 0.15)),
    "different groups": (Segment(0.6, 0.04), Segment(0.3, 0.16), Segment(0.1, 0.48)),
    "very different groups": (Segment(0.8, 0.0075), Segment(0.2, 0.57)),
}


@dataclass(frozen=True)
class KpiTable:
    """One row for each visit: which group it is in, and whether it converted."""

    segment: npt.NDArray[np.int64]
    converted: npt.NDArray[np.bool_]

    @property
    def rate(self) -> float:
        """The exact conversion rate, from reading every row."""
        return float(self.converted.mean())


def segmented_table(
    rows: int, segments: tuple[Segment, ...], random: np.random.Generator
) -> KpiTable:
    """A table in random order whose groups have exactly the given sizes and rates."""
    sizes = [round(part.share * rows) for part in segments]
    sizes[0] += rows - sum(sizes)
    segment = np.repeat(np.arange(len(segments)), sizes)
    converted = np.concatenate(
        [
            np.arange(size) < round(part.rate * size)
            for part, size in zip(segments, sizes, strict=True)
        ]
    )
    order = random.permutation(rows)
    return KpiTable(segment[order], converted[order])


def dated_table(rows: int, days: int, swing: float, random: np.random.Generator) -> KpiTable:
    """A table in date order, whose rate rises and falls by up to ``swing`` over the period."""
    day = np.arange(rows) * days // rows
    daily = RATE + swing * np.sin(2 * math.pi * day / days)
    return KpiTable(day, random.random(rows) < daily)


def shuffled(table: KpiTable, random: np.random.Generator) -> KpiTable:
    """The same rows in random order."""
    order = random.permutation(len(table.converted))
    return KpiTable(table.segment[order], table.converted[order])


# --- Drawing samples ------------------------------------------------------------------------------


def row_sample(table: KpiTable, sample_rows: int, random: np.random.Generator) -> float:
    """The rate in ``sample_rows`` random rows. A row can be drawn twice."""
    return float(table.converted[random.integers(len(table.converted), size=sample_rows)].mean())


def block_sample(table: KpiTable, blocks: int, random: np.random.Generator) -> float:
    """The rate in ``blocks`` random blocks of neighbouring rows, like DuckDB's quick sampler."""
    available = len(table.converted) // BLOCK_ROWS
    if not 1 <= blocks <= available:
        raise ValueError("Take at least one block, and no more than the table holds.")
    grouped = table.converted[: available * BLOCK_ROWS].reshape(available, BLOCK_ROWS)
    return float(grouped[random.permutation(available)[:blocks]].mean())


def stratified_sample(
    table: KpiTable, allocation: tuple[int, ...], random: np.random.Generator
) -> float:
    """Sample each group separately, then weight the rates by the groups' true sizes."""
    estimate = 0.0
    for group, wanted in enumerate(allocation):
        members = np.flatnonzero(table.segment == group)
        drawn = members[random.integers(len(members), size=wanted)]
        estimate += len(members) / len(table.segment) * float(table.converted[drawn].mean())
    return estimate


def allocate(segments: tuple[Segment, ...], sample_rows: int, best: bool) -> tuple[int, ...]:
    """Share a sample between groups by their size, or in the best possible way.

    The best split takes more from groups that are both big and hard to predict (Neyman's rule). It
    needs a guess at each group's rate, which a real analyst takes from last month's figures.
    """
    weights = [part.share * (_spread(part.rate) if best else 1) for part in segments]
    return tuple(max(1, round(sample_rows * weight / sum(weights))) for weight in weights)


def rows_saved(segments: tuple[Segment, ...], best: bool) -> float:
    """The share of the sample that splitting into groups saves at the same precision."""
    rate = sum(part.share * part.rate for part in segments)
    if best:
        variance = sum(part.share * _spread(part.rate) for part in segments) ** 2
    else:
        variance = sum(part.share * _spread(part.rate) ** 2 for part in segments)
    return 1 - variance / _spread(rate) ** 2


def _spread(rate: float) -> float:
    """The standard deviation of a yes-or-no column with this rate."""
    return math.sqrt(rate * (1 - rate))
