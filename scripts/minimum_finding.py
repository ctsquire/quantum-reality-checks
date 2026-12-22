"""Measure quantum minimum finding on small tables and cost it on 16 to 4,096 rows."""

from __future__ import annotations

import math
from dataclasses import asdict
from importlib.metadata import version
from random import Random
from typing import Any

from qdk import Context
from where_search import ESTIMATE_BITS, RESULTS, ROOT, VALUE_BITS, filter_cost, write

from reality_checks.data_warehouse.minimum import find_minimum, step_budget
from reality_checks.shared.resource_estimates import sweep

SEARCHES = RESULTS / "minimum-search.csv"
ESTIMATES = RESULTS / "minimum-estimates.csv"

CASES = (
    *((rows, kind) for rows in (8, 16) for kind in ("random", "duplicates", "first", "last")),
    (32, "random"),
)
RUNS = 40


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
                "paper_leading_term": round(22.5 * math.sqrt(rows), 2),
                "paper_step_budget": round(step_budget(rows), 2),
                "classical_checks": rows,
                "qdk_version": version("qdk"),
                "simulator": "qdk.Context sparse state",
            }
        )
    return records


def cost() -> list[dict[str, Any]]:
    """Estimate one whole run at the paper's leading term, ⌈22.5·√N⌉ Grover steps."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    records = []
    for loading in ("costed", "free"):
        runs = {}
        for bits in ESTIMATE_BITS:
            step = filter_cost(context, bits, loading == "free", whole_step=True, below=True)
            runs[2**bits] = step.repeated(math.ceil(22.5 * math.sqrt(2**bits)))
        records += [
            {
                "loading": loading,
                "value_bits": VALUE_BITS,
                "grover_steps": math.ceil(22.5 * math.sqrt(row.rows)),
                **asdict(row),
            }
            for row in sweep(runs)
        ]
    return records


if __name__ == "__main__":
    write(SEARCHES, measure())
    write(ESTIMATES, cost())
