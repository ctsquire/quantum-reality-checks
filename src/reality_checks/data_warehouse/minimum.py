"""Run ``SELECT MIN(amount)`` with Dürr & Høyer's quantum minimum finding.

Start from a random row. Use Grover search to find any row with a smaller value, move to it, and
repeat until a fixed number of steps runs out. Dürr & Høyer (1996), *A quantum algorithm for
finding the minimum*, https://arxiv.org/abs/quant-ph/9607014.

The paper promises to be right at least half the time and proves that 22.5·√N steps, plus a smaller
term, are enough. That adds up several generous bounds. ``chance_right`` works out what the search
really needs, which is far less, and ``step_budget`` is set from it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from random import Random

import numpy as np
from numpy.typing import NDArray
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
    #: so a real run goes on to the limit set in advance.
    calls_to_reach: int
    #: Measured rows or blocks, each followed by one ordinary look at it.
    attempts: int


#: Steps allowed for each √N. On a big table the search needs 2.68·√N on average to reach the
#: minimum. Stopping there is right a little more than half the time.
STEPS_PER_ROOT = 2.7


def step_budget(places: int) -> int:
    """The Grover steps in one run, ⌈2.7·√N⌉, for a chance of at least 1/2 of the true minimum.

    It depends only on the number of places searched, so it is set before the run starts. Only
    Grover steps count, as in every other estimate here. Preparing and measuring are left out.
    """
    return math.ceil(STEPS_PER_ROOT * math.sqrt(places))


def chance_right(places: int, budget: int) -> float:
    """The least chance that ``find_minimum`` is right, over every table with this many places.

    This follows the search exactly instead of bounding it. Say t places beat the best so far. Each
    attempt picks at random from some numbers of steps, and j steps find one of the t with chance
    sin²((2j + 1)θ), where sin²θ = t/N (Boyer et al., Lemma 2). Each of the t is then equally likely
    to be the new best. That gives the chance of reaching the minimum within any number of steps for
    t = 1, then t = 2, and so on up to the random starting place.

    If all values differ, moving to the k-th smallest leaves k - 1 better ones. If some are equal it
    leaves fewer, so this takes the worst chance over every number up to k - 1. Tables that are not
    full start from one of the first places in that order, which can only help.

    The work grows as N², so this is for up to a few thousand places.
    """
    if places < 2:
        raise ValueError("A search needs at least two places.")
    better = np.arange(1, places)
    angles = np.arcsin(np.sqrt(better / places))[:, None]
    steps = np.arange(math.ceil(math.sqrt(places)))
    hit = np.sin((2 * steps + 1) * angles) ** 2
    # Row t - 1, column b: the chance that a search with t better places has used b steps and is
    # still running, and the chance that it succeeded with exactly b.
    running = np.zeros((places - 1, budget + 1))
    running[:, 0] = 1
    found = np.zeros_like(running)
    limit = 1.0
    # Leaving out what is still running at the end can only make the answer smaller.
    while running.sum(axis=1).max() > 1e-6:
        choices = math.ceil(limit)
        missed = np.zeros_like(running)
        for j in range(min(choices, budget + 1)):
            arrived = running[:, : budget + 1 - j] / choices
            found[:, j:] += arrived * hit[:, j, None]
            missed[:, j:] += arrived * (1 - hit[:, j, None])
        running = missed
        limit = min(GROWTH * limit, math.sqrt(places))
    # Chances of being right within b steps, added up over the places a search may move to. The
    # first is the minimum itself.
    worst: NDArray[np.float64] = np.ones(budget + 1)
    total: NDArray[np.float64] = np.ones(budget + 1)
    for t in range(1, places):
        right = np.convolve(found[t - 1], total / t)[: budget + 1]
        worst = np.minimum(worst, right)
        total = total + worst
    return float(total[budget] / places)


def find_minimum(
    context: Context,
    table: Sequence[int],
    random: Random,
    *,
    budget: int | None = None,
    block_rows: int = 1,
) -> MinimumResult:
    """Return the smallest value found within the budget of steps.

    With the default budget this is the true minimum with probability at least 1/2. Run it again and
    keep the smaller answer to be surer. Values are unsigned. Load ``quantum/data-warehouse`` into
    ``context``.

    With ``block_rows`` above 1, this is the same algorithm on a shorter list: the smallest value in
    each block. A block's smallest value is below the best so far exactly when some row in it is,
    which is what the quantum filter marks. Each block measured is read in the ordinary way to find
    its smallest value. The promise covers any list, so it holds with N as the number of blocks. It
    needs a fair choice of starting block, even if the last one is only part full.
    """
    # Spare addresses hold the largest value, which is never below the current best.
    values, width = padded_table(table, max(table, default=0))
    places = len(values) // block_rows
    largest_limit = math.sqrt(places)
    remaining = step_budget(places) if budget is None else budget

    def smallest_in(block: int) -> int:
        return min(range(block * block_rows, (block + 1) * block_rows), key=values.__getitem__)

    row = smallest_in(random.randrange(math.ceil(len(table) / block_rows)))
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
        else:
            limit = min(GROWTH * limit, largest_limit)
    return MinimumResult(row, values[row], oracle_calls, calls_to_reach, attempts)
