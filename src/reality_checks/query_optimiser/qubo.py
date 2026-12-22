"""Write the left-deep join-order problem as a QUBO, the form quantum optimisers need.

A QUBO is a list of yes/no choices and a score to minimise. The score may only contain single
choices and products of two choices. The choices and the rules for a valid order come from
Schönberger, Trummer & Mauerer, "Quantum-Inspired Digital Annealing for Join Ordering", PVLDB
17(3), 2023, https://www.vldb.org/pvldb/vol17/p511-schonberger.pdf:

- Section 4.1: choice roj(r, j) says whether table r is already present in join j. Term HV_a makes
  join j hold exactly j + 1 tables. Term HV_b keeps a table present once it has been joined.
- Section 4.3: the penalty weight is the largest possible cost plus a little (A = C_max + ε), so
  breaking a rule can never pay off.

The last join always holds every table, so it gets no choices. The paper's own count of its
variables, (R + P)(J - 1) in Section 4.3, leaves it out too.

The cost differs from the paper, which approximates it with thresholds, extra choices for each join
condition and extra "buffer" choices (Section 4.2). Here it needs no extra choices, because it is
one of:

- ``"log"``: the logarithm of every join's row count, added up. This is the paper's LogIntCard
  (Section 4.2.1), with its predicate choice paj(p, j) replaced by the product of the two table
  choices that it stands for. It works for any number of tables but is not the usual cost.
- ``"c_out"``: the usual cost, the row counts themselves added up, with no approximation. This
  works for up to five tables (see ``_c_out_terms``), unless the tables are so large that rounding
  could change which order is best (see ``_check_precision``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Literal, TypeAlias

import numpy as np
import numpy.typing as npt

from reality_checks.query_optimiser.joins import (
    JoinQuery,
    Measure,
    left_deep_orders,
    row_count,
)

Floats: TypeAlias = npt.NDArray[np.float64]
Cost: TypeAlias = Literal["c_out", "log"]

MEASURES: dict[Cost, Measure] = {"c_out": row_count, "log": math.log10}
#: Beyond this, a table of every assignment's energy would not fit in ordinary memory.
MOST_QUBITS_TO_ENUMERATE = 26


class PrecisionError(ValueError):
    """The costs are too small beside the penalty for ordinary (64-bit) numbers to hold both."""


@dataclass(frozen=True)
class Ising:
    """The same score in the ±1 form that quantum circuits use.

    Energy = constant + Σ fields[i]·z[i] + Σ couplings[i, k]·z[i]·z[k] for i < k. A qubit measured
    as 0 has z = +1 and means "no"; a qubit measured as 1 has z = -1 and means "yes".
    """

    fields: Floats
    couplings: Floats
    constant: float


@dataclass(frozen=True)
class Qubo:
    """Energy = offset + Σ coefficients[i, k]·x[i]·x[k] for i ≤ k, where each x is 0 or 1."""

    choices: tuple[str, ...]
    coefficients: Floats
    offset: float
    penalty: float

    @property
    def rounding_error(self) -> float:
        """The furthest that rounding can move an energy, here or in the ±1 form.

        Each addition or multiplication is wrong by at most half of ``eps`` times the numbers in
        it. Building and adding up the score puts no number through more than about 4 operations
        per choice, plus a few. The sizes of all the numbers together limit any partial sum.
        """
        operations = 4 * len(self.choices) + 16
        largest_sum = abs(self.offset) + float(np.abs(self.coefficients).sum())
        return operations * float(np.finfo(np.float64).eps) / 2 * largest_sum

    def energies(self, assignments: npt.ArrayLike) -> Floats:
        """The energy of each row of 0s and 1s."""
        bits = np.atleast_2d(np.asarray(assignments, dtype=np.float64))
        energies: Floats = self.offset + ((bits @ self.coefficients) * bits).sum(axis=1)
        return energies

    def every_energy(self) -> Floats:
        """The energy of every assignment. Bit i of the position is the value of choice i."""
        count = len(self.choices)
        if count > MOST_QUBITS_TO_ENUMERATE:
            raise ValueError(f"{count} choices are too many to try every assignment.")
        half = count // 2
        low, high = all_bits(half), all_bits(count - half)
        energies = low @ self.coefficients[:half, half:] @ high.T
        energies += ((low @ self.coefficients[:half, :half]) * low).sum(axis=1)[:, None]
        energies += ((high @ self.coefficients[half:, half:]) * high).sum(axis=1)[None, :]
        energies += self.offset
        return np.asarray(energies.T.reshape(-1), dtype=np.float64)

    def to_ising(self) -> Ising:
        """Replace each choice x by (1 - z) / 2."""
        linear = np.diag(self.coefficients)
        pairs = self.coefficients - np.diag(linear)
        return Ising(
            fields=-linear / 2 - (pairs.sum(axis=0) + pairs.sum(axis=1)) / 4,
            couplings=pairs / 4,
            constant=float(self.offset + linear.sum() / 2 + pairs.sum() / 4),
        )


def all_bits(count: int) -> Floats:
    """Every assignment of ``count`` choices, one per row. Row number bit i is choice i."""
    return (np.arange(1 << count)[:, None] >> np.arange(count) & 1).astype(np.float64)


@dataclass(frozen=True)
class _JoinTerms:
    """One join's cost as a constant, single choices and products of two choices.

    ``lowest`` is no more than the cost for any choice of tables at all. ``highest`` is no less
    than the cost for any choice with the right number of tables.
    """

    constant: float
    linear: Floats
    pairs: Floats
    lowest: float
    highest: float


def _log_terms(query: JoinQuery, size: int) -> _JoinTerms:
    """The logarithm of a product is a sum, so tables add up and each condition is one pair."""
    count = len(query.tables)
    linear = np.log10(np.array(query.rows))
    pairs = np.zeros((count, count))
    for (a, b), share in query.selectivities.items():
        pairs[a, b] = math.log10(share)
    # Table logarithms are never negative and condition logarithms are never positive.
    return _JoinTerms(0.0, linear, pairs, float(pairs.sum()), float(np.sort(linear)[-size:].sum()))


def _c_out_terms(query: JoinQuery, size: int) -> _JoinTerms:
    """Exact row counts, for joins holding two tables or missing at most two.

    With exactly two tables present, "a and b are present" is a product of two choices, so each
    pair can simply carry its own row count. The same works for the one or two tables that are
    still missing. In a six-table query the three-table join is out of reach: it has 20 possible
    row counts, but only 15 can be set independently with single choices and pairs.
    """
    count = len(query.tables)
    everything = (1 << count) - 1
    linear: Floats = np.zeros(count)
    pairs: Floats = np.zeros((count, count))
    constant = 0.0
    if size == 2:
        for a, b in combinations(range(count), 2):
            pairs[a, b] = query.sizes[1 << a | 1 << b]
        highest = pairs.max()
    elif size == count - 1:
        linear = -np.array([query.sizes[everything ^ 1 << table] for table in range(count)])
        constant, highest = -linear.sum(), -linear.min()
    elif size == count - 2:
        for a, b in combinations(range(count), 2):
            rows = query.sizes[everything ^ 1 << a ^ 1 << b]  # times (1 - x[a]) * (1 - x[b])
            pairs[a, b] = rows
            linear[[a, b]] -= rows
            constant += rows
        highest = pairs.max()
    else:
        raise ValueError("The exact C_out encoding works for three to five tables.")
    # Every row count is multiplied by 0 or 1 whatever the choices, so no cost is below zero.
    return _JoinTerms(float(constant), linear, pairs, 0.0, float(highest))


def _check_precision(query: JoinQuery, qubo: Qubo) -> None:
    """Refuse an exact C_out encoding if rounding could change which order is best.

    Costs are stored in the same numbers as the penalty, which can be a trillion times larger, so
    their last digits are lost. That is harmless while the best order beats the next by more than
    the error on both. There are at most 60 orders to look at, because this encoding stops at five
    tables. The last join costs the same for every order, so it is left out.
    """
    costs = []
    for order in left_deep_orders(len(query.tables)):
        members, cost = 1 << order[0], 0.0
        for table in order[1:-1]:
            members |= 1 << table
            cost += query.sizes[members]
        costs.append(cost)
    best = min(costs)
    # Orders with truly equal costs can differ in the last few digits. Either is a right answer.
    tie = best * (1 + 64 * float(np.finfo(np.float64).eps))
    gap = min((cost - best for cost in costs if cost > tie), default=math.inf)
    # Written this way round so that an overflow, which gives "not a number", is refused too.
    if not gap > 2 * qubo.rounding_error:
        raise PrecisionError(
            f"These tables are too large for the exact C_out encoding. The two cheapest orders "
            f"differ by {gap:.3g} rows, but rounding can move each score by up to "
            f"{qubo.rounding_error:.3g}. Use the log cost instead."
        )


def encode(query: JoinQuery, cost: Cost) -> Qubo:
    """Build the QUBO. For every valid order its energy, offset included, is the plan's cost.

    There is one choice per table and join, except for the last join: choice
    ``(join - 1) * tables + table`` says whether that table is present in that join. The constant
    part, ``offset``, is the same for every order, so an optimiser may ignore it.

    Raises PrecisionError if ``"c_out"`` would be too inexact. The log cost needs no such check:
    its penalty is only a few times its costs, so rounding cannot shift an order's row counts by
    more than a tiny share.
    """
    count = len(query.tables)
    if count < 3:
        raise ValueError("Two tables have only one join order, so there is nothing to choose.")
    joins = range(1, count - 1)
    build = _c_out_terms if cost == "c_out" else _log_terms
    terms = [build(query, join + 1) for join in joins]
    # A valid order costs at most the sum of `highest`. An invalid assignment pays at least one
    # penalty and costs at least the sum of `lowest`. The extra 1% keeps the gap well clear of
    # rounding error, and the 1 covers the case where every cost is zero.
    penalty = 1 + 1.01 * sum(term.highest - term.lowest for term in terms)

    coefficients = np.zeros((count * len(joins),) * 2)
    offset = MEASURES[cost](query.sizes[-1])  # the last join
    for join, term in zip(joins, terms, strict=True):
        here = slice((join - 1) * count, join * count)
        wanted = join + 1
        # HV_a: (wanted - Σx)² = wanted² + Σ(1 - 2·wanted)x + Σ 2·x·x', because x² = x.
        coefficients[here, here] += term.pairs + penalty * 2 * np.triu(np.ones((count, count)), 1)
        coefficients[here, here] += np.diag(term.linear + penalty * (1 - 2 * wanted))
        offset += term.constant + penalty * wanted**2
        if join > 1:
            # HV_b: x[r, join - 1]·(1 - x[r, join]) for each table r.
            before = slice((join - 2) * count, (join - 1) * count)
            coefficients[before, before] += penalty * np.eye(count)
            coefficients[before, here] -= penalty * np.eye(count)
    choices = tuple(f"{table} is in join {join}" for join in joins for table in query.tables)
    qubo = Qubo(choices, coefficients, offset, penalty)
    if cost == "c_out":
        _check_precision(query, qubo)
    return qubo


def order_to_bits(order: Sequence[int]) -> tuple[int, ...]:
    """The choices that describe a left-deep order. The first two tables can be swapped."""
    count = len(order)
    return tuple(
        int(table in order[: join + 1]) for join in range(1, count - 1) for table in range(count)
    )


def bits_to_order(bits: Sequence[int], count: int) -> tuple[int, ...] | None:
    """Read a join order from the choices, or return None if they break a rule."""
    if len(bits) != count * (count - 2):
        raise ValueError(f"{count} tables need {count * (count - 2)} choices.")
    order: list[int] = []
    for join in range(1, count):
        start = (join - 1) * count
        present = [t for t in range(count) if join == count - 1 or bits[start + t]]
        if len(present) != join + 1 or not set(order) <= set(present):
            return None
        order += [table for table in present if table not in order]
    return tuple(order)
