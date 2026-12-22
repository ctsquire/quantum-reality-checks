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

from reality_checks.data_warehouse.search import GROWTH, block_search, padded_table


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
    #: Measured rows or blocks, each followed by one ordinary look at it.
    attempts: int


def step_budget(rows: int) -> float:
    """The paper's budget, 22.5·√N + 1.4·(log₂N)², for a chance of at least 1/2.

    A Grover step costs 1. Starting to search below a new best value costs log₂N. The paper
    charges that once per new value, not once per measurement.
    """
    return 22.5 * math.sqrt(rows) + 1.4 * math.log2(rows) ** 2


def find_minimum(
    context: Context,
    table: Sequence[int],
    random: Random,
    *,
    budget: float | None = None,
    block_rows: int = 1,
) -> MinimumResult:
    """Return the smallest value found within the budget of steps.

    With the paper's budget (the default) this is the true minimum with probability at least 1/2.
    Run it again and keep the smaller answer to be surer. Values are unsigned. Load
    ``quantum/data-warehouse`` into ``context``.

    With ``block_rows`` above 1, this is the same algorithm on a shorter list: the smallest value in
    each block. A block's smallest value is below the best so far exactly when some row in it is,
    which is what the quantum filter marks. Each block measured is read in the ordinary way to find
    its smallest value. The paper's promise covers any list, so it holds with N as the number of
    blocks.
    """
    # Spare addresses hold the largest value, which is never below the current best.
    values, width = padded_table(table, max(table, default=0))
    places = len(values) // block_rows
    largest_limit = math.sqrt(places)
    remaining = step_budget(places) if budget is None else budget

    def smallest_in(block: int) -> int:
        return min(range(block * block_rows, (block + 1) * block_rows), key=values.__getitem__)

    row = smallest_in(random.randrange(len(table)) // block_rows)
    remaining -= math.log2(places)
    oracle_calls = calls_to_reach = attempts = 0
    limit = 1.0
    while True:
        steps = random.randrange(math.ceil(limit))
        remaining -= steps
        if remaining < 0:
            break
        search_once = block_search(context, values, width, values[row], True, block_rows)
        found = smallest_in(search_once(steps))
        oracle_calls += steps
        attempts += 1
        if values[found] < values[row]:
            row, calls_to_reach, limit = found, oracle_calls, 1.0
            remaining -= math.log2(places)
        else:
            limit = min(GROWTH * limit, largest_limit)
    return MinimumResult(row, values[row], oracle_calls, calls_to_reach, attempts)
