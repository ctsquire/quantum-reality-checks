"""Measure quantum minimum finding on small tables, check its step limit, and cost whole runs.

The step limit is checked on every size up to 4,096 places exactly, and on far bigger ones by
playing out the search with each result drawn from its known chance. Neither needs a circuit.
"""

from __future__ import annotations

import math
from dataclasses import asdict
from importlib.metadata import version
from random import Random
from typing import Any

import numpy as np
from numpy.typing import NDArray
from qdk import Context
from where_search import ESTIMATE_BITS, RESULTS, ROOT, VALUE_BITS, filter_cost, write

from reality_checks.data_warehouse.minimum import chance_right, find_minimum, step_budget
from reality_checks.data_warehouse.search import GROWTH
from reality_checks.shared.resource_estimates import sweep

SEARCHES = RESULTS / "minimum-search.csv"
ESTIMATES = RESULTS / "minimum-estimates.csv"
LIMITS = RESULTS / "minimum-step-limit.csv"

CASES = (
    *((rows, kind) for rows in (8, 16) for kind in ("random", "duplicates", "first", "last")),
    (32, "random"),
)
RUNS = 40
EXACT_BITS = range(1, 13)
PLAYED_BITS = (12, 14, 20, 30, 40, 50, 60)
PLAYED_RUNS = 20_000


def small_table(rows: int, kind: str, random: Random) -> list[int]:
    """An eight-bit table: distinct random values, many ties, or the minimum at one end."""
    if kind == "duplicates":
        return [random.choice((20, 20, 60, 90, 200)) for _ in range(rows)]
    table = random.sample(range(256), rows)
    if kind in ("first", "last"):
        smallest = table.index(min(table))
        end = 0 if kind == "first" else rows - 1
        table[smallest], table[end] = table[end], table[smallest]
    return table


def measure() -> list[dict[str, Any]]:
    """Find the minimum of many small tables with fixed seeds."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    context.set_quantum_seed(6)
    random = Random(6)
    records = []
    for rows, kind in CASES:
        results = []
        correct = 0
        for _ in range(RUNS):
            table = small_table(rows, kind, random)
            result = find_minimum(context, table, random)
            correct += result.value == min(table)
            results.append(result)
        records.append(
            {
                "rows": rows,
                "table": kind,
                "runs": RUNS,
                "correct": correct,
                "promised_share_correct": 0.5,
                "mean_oracle_calls": round(sum(r.oracle_calls for r in results) / RUNS, 2),
                "mean_attempts": round(sum(r.attempts for r in results) / RUNS, 2),
                "mean_calls_to_reach_answer": round(
                    sum(r.calls_to_reach for r in results) / RUNS, 2
                ),
                "mean_total_checks": round(
                    sum(r.oracle_calls + r.attempts for r in results) / RUNS, 2
                ),
                "step_limit": step_budget(rows),
                "classical_checks": rows,
                "qdk_version": version("qdk"),
                "simulator": "qdk.Context sparse state",
            }
        )
    return records


def steps_to_reach(
    places: int, runs: int, group: int, random: np.random.Generator
) -> NDArray[np.float64]:
    """Play out the search with no step limit, and return the steps each run took to be right.

    It follows ``minimum.find_minimum``, but draws each result from its exact chance instead of
    running a circuit. Each value is shared by ``group`` places, or by one if all values differ.
    """

    def better_than(places_in_order: NDArray[np.int64]) -> NDArray[np.int64]:
        return places_in_order // group * group

    better = better_than(random.integers(places, size=runs))
    used, limit = np.zeros(runs), np.ones(runs)
    while (going := np.flatnonzero(better)).size:
        steps = random.integers(np.ceil(limit[going]).astype(np.int64))
        used[going] += steps
        angles = np.arcsin(np.sqrt(better[going] / places))
        hit = random.random(going.size) < np.sin((2 * steps + 1) * angles) ** 2
        moved, missed = going[hit], going[~hit]
        better[moved], limit[moved] = better_than(random.integers(better[moved])), 1
        limit[missed] = np.minimum(GROWTH * limit[missed], math.sqrt(places))
    return used


def limits() -> list[dict[str, Any]]:
    """How often the search is right when it stops at its step limit."""
    records = []
    for bits in EXACT_BITS:
        limit = step_budget(2**bits)
        chance = chance_right(2**bits, limit)
        records.append(
            {
                "places": 2**bits,
                "step_limit": limit,
                "table": "worst of every table",
                "method": "worked out exactly",
                "chance_right": round(chance, 3),
            }
        )
    random = np.random.default_rng(6)
    for bits in PLAYED_BITS:
        for table, group in (("all different", 1), ("each value ten times", 10)):
            used = steps_to_reach(2**bits, PLAYED_RUNS, group, random)
            limit, root = step_budget(2**bits), math.sqrt(2**bits)
            records.append(
                {
                    "places": 2**bits,
                    "step_limit": limit,
                    "table": table,
                    "method": f"{PLAYED_RUNS:,} runs played out",
                    "chance_right": round(float(np.mean(used <= limit)), 3),
                    "chance_right_with_twice_the_steps": round(
                        float(np.mean(used <= 2 * limit)), 3
                    ),
                    "mean_steps_to_reach_per_root": round(float(np.mean(used)) / root, 2),
                    "steps_per_root_to_be_right_99%": round(
                        float(np.quantile(used, 0.99)) / root, 2
                    ),
                }
            )
    return [{**dict.fromkeys(records[-1], ""), **record} for record in records]


def cost() -> list[dict[str, Any]]:
    """Estimate one whole run at its step limit, ⌈2.7·√N⌉ Grover steps."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    records = []
    for loading in ("costed", "free"):
        runs = {}
        for bits in ESTIMATE_BITS:
            step = filter_cost(context, bits, loading == "free", whole_step=True, below=True)
            runs[2**bits] = step.repeated(step_budget(2**bits))
        records += [
            {
                "loading": loading,
                "value_bits": VALUE_BITS,
                "grover_steps": step_budget(row.rows),
                **asdict(row),
            }
            for row in sweep(runs)
        ]
    return records


if __name__ == "__main__":
    write(SEARCHES, measure())
    write(LIMITS, limits())
    write(ESTIMATES, cost())
