"""Score join orders and find the best one exactly, the way database textbooks do.

A database joins tables two at a time. The order changes how many rows each step produces, and the
usual score, called C_out, adds those row counts up. Lower is better.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import permutations
from random import Random
from typing import Literal, TypeAlias

#: A plan is a table number, or a pair of plans that are joined together.
Plan: TypeAlias = int | tuple["Plan", "Plan"]
#: What one join costs, given how many rows it produces. C_out uses the row count itself.
Measure: TypeAlias = Callable[[float], float]
Shape: TypeAlias = Literal["chain", "star", "cycle"]


def row_count(size: float) -> float:
    """The C_out measure: a join costs the rows it produces."""
    return size


@dataclass(frozen=True)
class JoinQuery:
    """Tables to join, with estimated row counts.

    ``selectivities[a, b]`` (with a < b) is the share of all row pairs that survives the join
    condition between tables a and b. Pairs without a condition keep every row pair.
    """

    name: str
    tables: tuple[str, ...]
    rows: tuple[float, ...]
    selectivities: Mapping[tuple[int, int], float]

    def __post_init__(self) -> None:
        count = len(self.tables)
        if count < 2 or len(self.rows) != count:
            raise ValueError("Give at least two tables, each with a row count.")
        if any(rows < 1 for rows in self.rows):
            raise ValueError("Every table needs at least one row.")
        if any(not 0 <= a < b < count for a, b in self.selectivities):
            raise ValueError("Each condition must name two different tables, lower number first.")
        if any(not 0 < share <= 1 for share in self.selectivities.values()):
            raise ValueError("Selectivities must be above 0 and at most 1.")

    @cached_property
    def sizes(self) -> tuple[float, ...]:
        """Estimated rows after joining each set of tables. Bit t of the index means table t."""
        sizes = [1.0]
        for members in range(1, 1 << len(self.tables)):
            newest = members.bit_length() - 1
            rest = members ^ (1 << newest)
            size = sizes[rest] * self.rows[newest]
            for (a, b), share in self.selectivities.items():
                if b == newest and rest >> a & 1:
                    size *= share
            sizes.append(size)
        return tuple(sizes)

    def named(self, plan: Plan) -> str:
        """Write a plan with table names, for example ``((orders customer) lineitem)``."""
        if isinstance(plan, int):
            return self.tables[plan]
        return f"({self.named(plan[0])} {self.named(plan[1])})"


def left_deep(order: Sequence[int]) -> Plan:
    """The plan that joins the first two tables, then adds one table at a time."""
    plan: Plan = order[0]
    for table in order[1:]:
        plan = (plan, table)
    return plan


def leaves(plan: Plan) -> tuple[int, ...]:
    """The tables in a plan, left to right. For a left-deep plan this is its join order."""
    return (plan,) if isinstance(plan, int) else leaves(plan[0]) + leaves(plan[1])


def is_left_deep(plan: Plan) -> bool:
    """Whether every join adds a single table. Which side it is on does not matter here."""
    if isinstance(plan, int):
        return True
    first, second = plan
    if isinstance(first, int):
        first, second = second, first
    return isinstance(second, int) and is_left_deep(first)


def plan_cost(query: JoinQuery, plan: Plan, measure: Measure = row_count) -> float:
    """Add up the cost of every join in a plan, including the last one."""
    if isinstance(plan, int):
        return 0.0
    members = sum(1 << table for table in leaves(plan))
    inputs = plan_cost(query, plan[0], measure) + plan_cost(query, plan[1], measure)
    return inputs + measure(query.sizes[members])


def has_cross_product(query: JoinQuery, plan: Plan) -> bool:
    """Whether some join in the plan has no condition linking its two sides."""
    if isinstance(plan, int):
        return False
    pairs = ((min(a, b), max(a, b)) for a in leaves(plan[0]) for b in leaves(plan[1]))
    unlinked = not any(pair in query.selectivities for pair in pairs)
    return unlinked or any(has_cross_product(query, side) for side in plan)


def left_deep_orders(count: int) -> Iterator[tuple[int, ...]]:
    """Every different left-deep order. Swapping the first two tables changes nothing."""
    return (order for order in permutations(range(count)) if order[0] < order[1])


def best_plan(query: JoinQuery, measure: Measure = row_count, *, bushy: bool = False) -> Plan:
    """The cheapest plan, by dynamic programming over sets of tables (DPsize).

    This is DPsize as in Figure 1 of Moerkotte & Neumann (VLDB 2006), except that joins without a
    condition are allowed. It builds the best plan for every set of two tables, then three, and so
    on. ``bushy`` also allows joining two groups that each hold several tables.
    """
    count = len(query.tables)
    best: dict[int, tuple[float, Plan]] = {1 << table: (0.0, table) for table in range(count)}
    by_size: list[list[int]] = [[], [1 << table for table in range(count)]]
    for size in range(2, count + 1):
        found: dict[int, tuple[float, Plan]] = {}
        for right_size in range(1, size // 2 + 1 if bushy else 2):
            for left in by_size[size - right_size]:
                for right in by_size[right_size]:
                    if left & right:
                        continue
                    cost = best[left][0] + best[right][0] + measure(query.sizes[left | right])
                    if left | right not in found or cost < found[left | right][0]:
                        found[left | right] = (cost, (best[left][1], best[right][1]))
        best.update(found)
        by_size.append(list(found))
    return best[(1 << count) - 1][1]


def random_query(count: int, shape: Shape, random: Random) -> JoinQuery:
    """A made-up query whose conditions form a chain, a star or a cycle.

    Tables have 10 to 1,000,000 rows. A condition keeps between 1/(rows in the larger table) and
    all of the row pairs. Both are spread evenly on a logarithmic scale.
    """
    rows = tuple(float(round(10 ** random.uniform(1, 6))) for _ in range(count))
    if shape == "star":
        pairs = [(0, table) for table in range(1, count)]
    else:
        pairs = [(table, table + 1) for table in range(count - 1)]
        if shape == "cycle":
            pairs.append((0, count - 1))
    selectivities = {(a, b): max(rows[a], rows[b]) ** -random.random() for a, b in pairs}
    tables = tuple(f"t{table}" for table in range(count))
    return JoinQuery(f"random {shape}", tables, rows, selectivities)
