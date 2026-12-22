"""Run ``SELECT MIN(amount)`` with Dürr & Høyer's quantum minimum finding.

Start from a random row. Use Grover search to find any row with a smaller value, move to it, and
repeat until the budget of steps runs out. Dürr & Høyer (1996), *A quantum algorithm for
finding the minimum*, https://arxiv.org/abs/quant-ph/9607014.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from random import Random

from qdk import Context

from reality_checks.data_warehouse.search import GROWTH, padded_table


@dataclass(frozen=True)
class MinimumResult:
    """The smallest value found and the work it took."""

    row: int
    value: int
    #: Grover steps used. Each one reads the table and then clears the read.
    oracle_calls: int
    #: Oracle calls used when this value was first reached. The algorithm cannot know it is done,
    #: so a real run pays for the whole budget.
    calls_to_reach: int
    #: Measured rows, each followed by one ordinary look at the row.
    attempts: int


def step_budget(rows: int) -> float:
    """The paper's budget, 22.5·√N + 1.4·(log₂N)², for a chance of at least 1/2.

    A Grover step costs 1. Starting to search below a new best value costs log₂N. The paper
    charges that once per new value, not once per measurement.
    """
    return 22.5 * math.sqrt(rows) + 1.4 * math.log2(rows) ** 2


def find_minimum(
    context: Context, table: Sequence[int], random: Random, *, budget: float | None = None
) -> MinimumResult:
    """Return the smallest value found within the budget of steps.

    With the paper's budget (the default) this is the true minimum with probability at least 1/2.
    Run it again and keep the smaller answer to be surer. Values are unsigned. Load
    ``quantum/data-warehouse`` into ``context``.
    """
    # Spare addresses hold the largest value, which is never below the current best.
    values, width = padded_table(table, max(table, default=0))
    search_once = context.code.RealityChecks.DataWarehouse.SearchOnce
    largest_limit = math.sqrt(len(values))
    remaining = step_budget(len(values)) if budget is None else budget

    row = random.randrange(len(table))
    remaining -= math.log2(len(values))
    oracle_calls = calls_to_reach = attempts = 0
    limit = 1.0
    while True:
        steps = random.randrange(math.ceil(limit))
        remaining -= steps
        if remaining < 0:
            break
        found = int(search_once(values, width, values[row], True, steps))
        oracle_calls += steps
        attempts += 1
        if values[found] < values[row]:
            row, calls_to_reach, limit = found, oracle_calls, 1.0
            remaining -= math.log2(len(values))
        else:
            limit = min(GROWTH * limit, largest_limit)
    return MinimumResult(row, values[row], oracle_calls, calls_to_reach, attempts)
