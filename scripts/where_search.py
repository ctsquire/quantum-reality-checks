"""Measure the Grover filter on small tables and cost it on tables of 16 to 4,096 rows."""

from __future__ import annotations

import csv
import math
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from random import Random
from typing import Any

from qdk import Context

from reality_checks.data_warehouse.search import find_match
from reality_checks.shared.resource_estimates import LogicalCost, sweep

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments/data-warehouse/results"
SEARCHES = RESULTS / "where-search.csv"
ESTIMATES = RESULTS / "where-estimates.csv"

SIZES = (8, 16, 32)
RUNS = 100
BOUND = 100  # small tables hold eight-bit values; rows above this match
ESTIMATE_BITS = range(4, 13)
VALUE_BITS = 32
ESTIMATE_BOUND = 1_234_567_890


def small_table(rows: int, matches: int, random: Random) -> list[int]:
    """A shuffled eight-bit table with exactly ``matches`` values above the bound."""
    table = [random.randrange(BOUND + 1, 256) for _ in range(matches)]
    table += [random.randrange(BOUND + 1) for _ in range(rows - matches)]
    random.shuffle(table)
    return table


def measure() -> list[dict[str, Any]]:
    """Search each kind of table repeatedly, with a new table and fixed seeds."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    context.set_quantum_seed(5)
    random = Random(5)
    records = []
    for rows in SIZES:
        for matches in (0, 1, 3, rows):
            found = correct = calls = attempts = 0
            for _ in range(RUNS):
                table = small_table(rows, matches, random)
                result = find_match(context, table, BOUND, random)
                found += result.row is not None
                correct += (result.row is None) == (matches == 0)
                calls += result.oracle_calls
                attempts += result.attempts
            records.append(
                {
                    "rows": rows,
                    "matching_rows": matches,
                    "runs": RUNS,
                    "found": found,
                    "correct": correct,
                    "mean_oracle_calls": round(calls / RUNS, 2),
                    "mean_attempts": round(attempts / RUNS, 2),
                    "mean_total_checks": round((calls + attempts) / RUNS, 2),
                    "paper_bound_calls": round(4.5 * math.sqrt(rows / matches), 2)
                    if 0 < matches <= 3 * rows / 4  # the range the paper's theorem covers
                    else "",
                    "classical_expected_checks": round((rows + 1) / (matches + 1), 2)
                    if matches
                    else rows,
                    "qdk_version": version("qdk"),
                    "simulator": "qdk.Context sparse state",
                }
            )
    return records


def filter_cost(
    context: Context, bits: int, free: bool, whole_step: bool, below: bool = False
) -> LogicalCost:
    """Count one oracle call, or one Grover step, over a table of 2^bits random 32-bit values."""
    code = context.code.RealityChecks.DataWarehouse
    if free:
        counts = context.logical_counts(
            code.EstimateFreeFilter, bits, VALUE_BITS, ESTIMATE_BOUND, below, whole_step
        )
    else:
        random = Random(bits)
        table = [2**VALUE_BITS - 1] + [random.randrange(2**VALUE_BITS) for _ in range(2**bits - 1)]
        counts = context.logical_counts(
            code.EstimateCostedFilter, table, VALUE_BITS, ESTIMATE_BOUND, below, whole_step
        )
    return LogicalCost.from_counts(counts)


def cost() -> list[dict[str, Any]]:
    """Estimate both units of work with both loading assumptions on every hardware profile."""
    context = Context(project_root=str(ROOT / "quantum/data-warehouse"))
    records = []
    for unit in ("oracle call", "Grover step"):
        for loading in ("costed", "free"):
            costs = {
                2**bits: filter_cost(context, bits, loading == "free", unit == "Grover step")
                for bits in ESTIMATE_BITS
            }
            records += [
                {
                    "unit": unit,
                    "loading": loading,
                    "value_bits": VALUE_BITS,
                    "ccz_gates": costs[row.rows].ccz_gates,
                    "measurements": costs[row.rows].measurements,
                    **asdict(row),
                }
                for row in sweep(costs)
            ]
    return records


def write(path: Path, records: list[dict[str, Any]]) -> None:
    """Write one CSV with Unix line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    write(SEARCHES, measure())
    write(ESTIMATES, cost())
