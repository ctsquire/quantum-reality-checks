"""Write join-order problems as QUBOs and compare the answers with exact search and DuckDB.

``instances`` asks DuckDB for the TPC-H estimates and ``timings`` runs the queries. Both need the
internet the first time, to download DuckDB's tpch extension. ``compare`` needs only the committed
instances.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from pathlib import Path
from random import Random
from typing import Any, get_args

import duckdb
import numpy as np

from reality_checks.data_warehouse.classical import hardware
from reality_checks.query_optimiser import tpch
from reality_checks.query_optimiser.joins import (
    JoinQuery,
    Shape,
    best_plan,
    has_cross_product,
    is_left_deep,
    leaves,
    left_deep,
    left_deep_orders,
    plan_cost,
    random_query,
)
from reality_checks.query_optimiser.qubo import (
    MEASURES,
    Cost,
    Floats,
    PrecisionError,
    Qubo,
    encode,
    order_to_bits,
)

RESULTS = Path(__file__).resolve().parents[1] / "experiments/query-optimiser/results"
INSTANCES = "join-order-instances.json"
PLANS = "join-order-plans.csv"
ENCODINGS = "join-order-encodings.csv"
AGREEMENT = "join-order-agreement.csv"
TIMINGS = "join-order-timings.csv"

RANDOM_QUERIES = 200
SEED = 16
#: Two costs this close count as equal, so that rounding cannot change a result.
SAME = 1 + 1e-9


def read_instances(folder: Path = RESULTS) -> list[dict[str, Any]]:
    """The recorded DuckDB estimates and plans."""
    recorded: dict[str, Any] = json.loads((folder / INSTANCES).read_text(encoding="utf-8"))
    instances: list[dict[str, Any]] = recorded["queries"]
    return instances


def write_instances(connection: duckdb.DuckDBPyConnection, folder: Path) -> None:
    """Ask DuckDB for its estimates and plans, and record them unchanged."""
    recorded = {
        "benchmark": "TPC-H, from DuckDB's tpch extension",
        "scale_factor": tpch.SCALE_FACTOR,
        "duckdb_version": duckdb.__version__,
        "queries": [tpch.make_instance(connection, source) for source in tpch.SOURCES],
    }
    text = json.dumps(recorded, indent=2) + "\n"
    (folder / INSTANCES).write_text(text, encoding="utf-8", newline="\n")


def log_choice(query: JoinQuery) -> tuple[int, ...]:
    """The best order by log cost. If several tie, the one with the worst usual cost."""
    costs = {
        order: plan_cost(query, left_deep(order), MEASURES["log"])
        for order in left_deep_orders(len(query.tables))
    }
    lowest = min(costs.values())
    ties = [order for order, cost in costs.items() if cost <= lowest + 1e-9]
    return max(ties, key=lambda order: plan_cost(query, left_deep(order)))


def compare_plans(instances: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score every method's plan by the same cost, C_out, using the same row estimates."""
    records = []
    for instance in instances:
        query = tpch.to_query(instance)
        exact, bushy = best_plan(query), best_plan(query, bushy=True)
        by_log = left_deep(log_choice(query))
        duckdb_plan = tpch.duckdb_plan(instance, query)
        best = plan_cost(query, exact)
        records.append(
            {
                "query": query.name,
                "tables": len(query.tables),
                "best_left_deep": " ".join(query.tables[t] for t in leaves(exact)),
                "best_left_deep_cost": round(best),
                "best_left_deep_has_cross_product": has_cross_product(query, exact),
                "best_any_shape": query.named(bushy),
                "best_any_shape_cost": round(plan_cost(query, bushy)),
                "log_choice": " ".join(query.tables[t] for t in leaves(by_log)),
                "log_choice_cost": round(plan_cost(query, by_log)),
                "log_choice_is_best": plan_cost(query, by_log) <= best * SAME,
                "duckdb_plan": query.named(duckdb_plan),
                "duckdb_plan_is_left_deep": is_left_deep(duckdb_plan),
                "duckdb_cost": round(plan_cost(query, duckdb_plan)),
                "duckdb_cost_by_its_own_estimates": sum(
                    join["estimated_rows"] for join in instance["duckdb_joins"]
                ),
                "estimated_final_rows": round(query.sizes[-1]),
                "actual_final_rows": instance["actual_rows"],
            }
        )
    return records


def split_by_validity(qubo: Qubo, count: int) -> tuple[Floats, Floats]:
    """The energies of all valid assignments, and of all invalid ones, by trying every one."""
    energies = qubo.every_energy()
    places = [
        sum(bit << place for place, bit in enumerate(order_to_bits(order)))
        for order in left_deep_orders(count)
    ]
    valid = np.zeros(len(energies), dtype=bool)
    valid[places] = True
    return energies[valid], energies[~valid]


def check_encodings(instances: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Try every assignment of every QUBO, and record how far apart valid and invalid ones are."""
    records = []
    for instance in instances:
        query = tpch.to_query(instance)
        count = len(query.tables)
        for cost in get_args(Cost):
            if cost == "c_out" and count > 5:
                continue
            qubo = encode(query, cost)
            valid, invalid = split_by_validity(qubo, count)
            exact = plan_cost(query, best_plan(query, MEASURES[cost]), MEASURES[cost])
            conditions = len(query.selectivities)
            records.append(
                {
                    "query": query.name,
                    "tables": count,
                    "cost": cost,
                    "qubits": len(qubo.choices),
                    "paper_qubits_before_thresholds": (count + conditions) * (count - 2),
                    "assignments": len(valid) + len(invalid),
                    "valid_assignments": len(valid),
                    "best_cost": f"{exact:.6g}",
                    "lowest_valid_energy": f"{valid.min():.6g}",
                    "highest_valid_energy": f"{valid.max():.6g}",
                    "lowest_invalid_energy": f"{invalid.min():.6g}",
                    "penalty": f"{qubo.penalty:.6g}",
                    "penalty_over_best_cost": f"{qubo.penalty / exact:.3g}",
                }
            )
    return records


def exact_encoding_refuses(query: JoinQuery) -> bool:
    """Whether the tables are too large for the exact C_out encoding's arithmetic."""
    try:
        encode(query, "c_out")
    except PrecisionError:
        return True
    return False


def measure_agreement() -> list[dict[str, Any]]:
    """How often the best order by log cost is also the best by the usual cost.

    Also counts the queries that the exact encoding refuses. It never covers six tables.
    """
    random = Random(SEED)
    records = []
    for count in (3, 4, 5, 6):
        for shape in get_args(Shape):
            ratios, refused = [], 0
            for _ in range(RANDOM_QUERIES):
                query = random_query(count, shape, random)
                chosen = plan_cost(query, left_deep(log_choice(query)))
                ratios.append(chosen / plan_cost(query, best_plan(query)))
                refused += count <= 5 and exact_encoding_refuses(query)
            records.append(
                {
                    "tables": count,
                    "conditions_form_a": shape,
                    "random_queries": RANDOM_QUERIES,
                    "log_choice_is_best": sum(ratio <= SAME for ratio in ratios),
                    "within_twice_the_best_cost": sum(ratio <= 2 for ratio in ratios),
                    "worst_ratio_to_best_cost": round(max(ratios), 2),
                    "exact_encoding_refused": refused if count <= 5 else "",
                }
            )
    return records


def write(path: Path, records: Sequence[dict[str, Any]]) -> None:
    """Write records as a CSV table."""
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print(f"\n{path.name}\n{path.read_text(encoding='utf-8')}")


def main(arguments: Sequence[str] | None = None) -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("instances", "compare", "timings"))
    parser.add_argument(
        "--output", type=Path, default=RESULTS, help="folder to write to (default: the results)"
    )
    options = parser.parse_args(arguments)
    folder: Path = options.output
    folder.mkdir(parents=True, exist_ok=True)
    if options.step == "instances":
        with tpch.load() as connection:
            write_instances(connection, folder)
        return
    instances = read_instances()
    if options.step == "compare":
        write(folder / PLANS, compare_plans(instances))
        write(folder / ENCODINGS, check_encodings(instances))
        write(folder / AGREEMENT, measure_agreement())
        return
    with tpch.load() as connection:
        results = tpch.timings(connection, [tpch.to_query(instance) for instance in instances])
    machine = hardware()
    write(folder / TIMINGS, [result | machine for result in results])


if __name__ == "__main__":
    main()
