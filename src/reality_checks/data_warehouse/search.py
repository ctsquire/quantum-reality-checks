"""Run ``SELECT ... WHERE amount > :bound LIMIT 1`` as a Grover search on the Q# simulator.

**Grover search** finds a matching row by repeating a step that makes matching rows more likely to
be measured. The right number of repeats depends on how many rows match, which a real query does
not know. This uses the standard answer: try a random number of steps, and slowly raise the limit
after each miss. Boyer, Brassard, Høyer & Tapp (1998), *Tight bounds on quantum searching*,
https://arxiv.org/abs/quant-ph/9605034.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from random import Random

import numpy as np
from qdk import Context

#: How fast the limit on Grover steps grows after a miss (the paper's λ).
GROWTH = 6 / 5


@dataclass(frozen=True)
class SearchResult:
    """The row found, or ``None``, and the work it took."""

    row: int | None
    #: Each Grover step calls the oracle once, which reads the table and then clears the read.
    oracle_calls: int
    #: Times the circuit was run. Each run ends with an ordinary look at the row or block measured.
    attempts: int
    #: Rows in each ordinary look: 1, unless the search was over blocks.
    block_rows: int = 1

    @property
    def total_checks(self) -> int:
        """Every time the filter was applied, by the oracle or by an ordinary look at a row."""
        return self.oracle_calls + self.attempts * self.block_rows


def attempts_needed(rows: int, miss_chance: float) -> int:
    """Tries after which an existing match has been missed with at most this probability.

    ``rows`` is the number of addresses searched. The chance of a miss is worked out exactly for
    every possible number of matching rows, and the worst case decides. The paper's proof only
    promises that a try succeeds 1 time in 4, which would mean searching far longer than needed.
    """
    if not 0 < miss_chance < 1:
        raise ValueError("The chance of a miss must be between 0 and 1.")
    angles = np.arcsin(np.sqrt(np.arange(1, rows) / rows))
    missed = np.ones(rows - 1)
    limit, attempts = 1.0, 0
    while missed.max() > miss_chance:
        choices = math.ceil(limit)
        # Average of sin²((2j + 1)θ) over j = 0 … choices − 1 (Lemma 2 of the paper).
        success = 0.5 - np.sin(4 * choices * angles) / (4 * choices * np.sin(2 * angles))
        missed *= 1 - success
        attempts += 1
        limit = min(GROWTH * limit, math.sqrt(rows))
    return attempts


def padded_table(table: Sequence[int], filler: int) -> tuple[list[int], int]:
    """Fill the table up to a power of two, and return it with the bits each value needs.

    The circuit covers a power-of-two number of addresses, so that is the size being searched.
    Spare addresses left empty would read zero, pass a "below" filter and crowd out real matches.
    """
    if len(table) < 2:
        raise ValueError("A search needs at least two rows.")
    if any(type(value) is not int or not 0 <= value < 2**62 for value in (*table, filler)):
        raise ValueError("Values and the bound must be unsigned integers that fit in 62 bits.")
    size = 2 ** (len(table) - 1).bit_length()
    values = [*table, *[filler] * (size - len(table))]
    return values, max(1, max(values).bit_length())


def find_match(
    context: Context,
    table: Sequence[int],
    bound: int,
    random: Random,
    *,
    below: bool = False,
    miss_chance: float = 0.01,
    block_rows: int = 1,
) -> SearchResult:
    """Return one row whose value is above ``bound`` (or below it), chosen by Grover search.

    ``row=None`` means no match was found. If a match exists, that happens with probability at most
    ``miss_chance``. Values are unsigned. Load ``quantum/data-warehouse`` into ``context``.

    With ``block_rows`` above 1 (a power of two), the search is over blocks of rows. Each step
    filters a whole block at once, so there are fewer places to search and fewer steps to take. The
    block measured is then read through in the ordinary way.
    """
    # The bound itself never passes either filter.
    values, width = padded_table(table, bound)
    search_once = block_search(context, values, width, bound, below, block_rows)
    places = len(values) // block_rows
    largest_limit = math.sqrt(places)
    limit = 1.0
    oracle_calls = attempts = 0
    for _ in range(attempts_needed(places, miss_chance)):
        steps = random.randrange(math.ceil(limit))
        block = search_once(steps)
        oracle_calls += steps
        attempts += 1
        for row in range(block * block_rows, (block + 1) * block_rows):
            if values[row] < bound if below else values[row] > bound:
                return SearchResult(row, oracle_calls, attempts, block_rows)
        limit = min(GROWTH * limit, largest_limit)
    return SearchResult(None, oracle_calls, attempts, block_rows)


def block_search(
    context: Context,
    values: Sequence[int],
    width: int,
    bound: int,
    below: bool,
    block_rows: int,
) -> Callable[[int], int]:
    """A function that runs the circuit once with some number of steps and measures a block.

    Several rows in a block may match. ``values`` must already fill a power of two.
    """
    if block_rows < 1 or block_rows & (block_rows - 1) or 2 * block_rows > len(values):
        raise ValueError("Blocks must hold a power of two rows, and there must be at least two.")
    code = context.code.RealityChecks.DataWarehouse
    if block_rows == 1:
        return lambda steps: int(code.SearchOnce(values, width, bound, below, steps))
    bits = block_rows.bit_length() - 1
    return lambda steps: int(code.SearchBlocksOnce(values, bits, width, bound, below, False, steps))
