"""Run ``SELECT ... WHERE amount > :bound LIMIT 1`` as a Grover search on the Q# simulator.

**Grover search** finds a matching row by repeating a step that makes matching rows more likely to
be measured. The right number of repeats depends on how many rows match, which a real query does
not know. This uses the standard answer: try a random number of steps, and slowly raise the limit
after each miss. Boyer, Brassard, Høyer & Tapp (1998), *Tight bounds on quantum searching*,
https://arxiv.org/abs/quant-ph/9605034.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from random import Random

from qdk import Context

#: How fast the limit on Grover steps grows after a miss (the paper's λ).
GROWTH = 6 / 5


@dataclass(frozen=True)
class SearchResult:
    """The row found, or ``None``, and the work it took."""

    row: int | None
    #: Each Grover step calls the oracle once, which reads the table and then clears the read.
    oracle_calls: int
    #: Times the circuit was run. Each run ends with one ordinary look at the measured row.
    attempts: int

    @property
    def total_checks(self) -> int:
        """Every time the filter was applied, by the oracle or by an ordinary look at a row."""
        return self.oracle_calls + self.attempts


def attempts_at_limit(miss_chance: float) -> int:
    """Tries needed at the full step limit to miss an existing match at most this often.

    Once the limit reaches √N, each try succeeds with probability at least 1/4 (Lemma 2 and
    Theorem 3 of the paper).
    """
    if not 0 < miss_chance < 1:
        raise ValueError("The chance of a miss must be between 0 and 1.")
    return math.ceil(math.log(miss_chance) / math.log(3 / 4))


def find_match(
    context: Context,
    table: Sequence[int],
    bound: int,
    random: Random,
    *,
    below: bool = False,
    miss_chance: float = 0.01,
) -> SearchResult:
    """Return one row whose value is above ``bound`` (or below it), chosen by Grover search.

    ``row=None`` means no match was found. If a match exists, that happens with probability at most
    ``miss_chance``. Values are unsigned. Load ``quantum/data-warehouse`` into ``context``.
    """
    if len(table) < 2:
        raise ValueError("A search needs at least two rows.")
    if any(type(value) is not int or not 0 <= value < 2**62 for value in (*table, bound)):
        raise ValueError("Values and the bound must be unsigned integers that fit in 62 bits.")
    # The circuit covers a power-of-two number of addresses, so that is the size being searched.
    # Fill the spare ones with the bound itself, which never passes either filter. Left empty they
    # would read zero, pass a "below" filter and crowd out the real matches.
    size = 2 ** (len(table) - 1).bit_length()
    values = [*table, *[bound] * (size - len(table))]
    width = max(1, max(values).bit_length())
    search_once = context.code.RealityChecks.DataWarehouse.SearchOnce
    largest_limit = math.sqrt(size)
    limit = 1.0
    oracle_calls = attempts = 0
    remaining = attempts_at_limit(miss_chance)
    while remaining > 0:
        if limit >= largest_limit:
            remaining -= 1
        steps = random.randrange(math.ceil(limit))
        row = int(search_once(values, width, bound, below, steps))
        oracle_calls += steps
        attempts += 1
        if values[row] < bound if below else values[row] > bound:
            return SearchResult(row, oracle_calls, attempts)
        limit = min(GROWTH * limit, largest_limit)
    return SearchResult(None, oracle_calls, attempts)
