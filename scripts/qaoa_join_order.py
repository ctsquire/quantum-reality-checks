"""Try QAOA on the TPC-H join-order problems, and work out what larger ones would cost.

- ``angles`` searches for the circuit's angles. This is the slow part, about a quarter of an hour.
- ``results`` runs the Q# circuit with the recorded angles, next to picking answers at random.
- ``costs`` sizes one run of the circuit on future hardware, for 3 to 18 tables.
- ``timings`` times DuckDB and exact search on made-up queries with 4 to 18 tables.
- ``compare`` sets the last two against each other and draws the chart. The chart needs Matplotlib.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path
from random import Random
from types import MappingProxyType
from typing import Any

import duckdb
from join_order import read_instances, write
from qdk import Context

from reality_checks.data_warehouse.classical import hardware
from reality_checks.query_optimiser import tpch
from reality_checks.query_optimiser.joins import (
    JoinQuery,
    best_plan,
    left_deep,
    left_deep_orders,
    plan_cost,
    random_query,
)
from reality_checks.query_optimiser.qaoa import (
    AngleSearch,
    Problem,
    best_of,
    chance_needed,
    circuit_cost,
    runs_for_certainty,
    sample,
    search_angles,
)
from reality_checks.query_optimiser.qubo import Cost, bits_to_order, encode, order_to_bits
from reality_checks.shared.resource_estimates import PROFILES, LogicalCost, sweep

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments/query-optimiser/results"
ANGLES = "qaoa-angles.csv"
OUTCOMES = "qaoa-results.csv"
COSTS = "qaoa-costs.csv"
TIMINGS = "qaoa-timings.csv"
BREAK_EVEN = "qaoa-break-even.csv"
CHART = "qaoa.png"

DEPTHS = (1, 2, 3, 4, 5)
SEED = 17
#: Random starting points for each angle search, and runs of the Q# circuit, by number of tables.
STARTS = {3: 200, 4: 200, 5: 40}
SHOTS = {3: 1000, 4: 1000, 5: 200}
#: What the angles were tuned for. The second needs the answer in advance, so it is only a limit.
AVERAGE, BEST_ORDER = "lowest average score", "best order (needs the answer)"
#: One attempt takes this many samples and keeps the cheapest valid order.
SAMPLES = 10
#: Runs of the circuit to average for one step of the angle search. An assumption.
RUNS_PER_AVERAGE = 1000

COST_TABLES = (3, 4, 5, 6, 8, 10, 12, 14, 16, 18)
COST_DEPTHS = (1, 5)
#: The accepted chance that hardware errors spoil one run. A spoiled run only wastes one sample.
ERROR_BUDGET = 0.01
OTHER_BUDGETS = (0.1, 0.001)  # tried at one size, to show how much this matters
OTHER_BUDGETS_AT = 10

TIMED_TABLES = (4, 6, 8, 10, 12, 14, 16, 18)
TIMED_REPEATS = 5
DUCKDB_STEP = "DuckDB chooses the join order"
DP_STEP = "Python finds the best left-deep order"
#: The quickest and slowest of the hardware profiles with ordinary gates.
SHOWN = ("qubit_gate_ns_e4/surface_code", "qubit_gate_us_e3/surface_code")


def small_queries() -> list[tuple[dict[str, Any], JoinQuery]]:
    """The recorded TPC-H queries that are small enough to simulate."""
    pairs = [(instance, tpch.to_query(instance)) for instance in read_instances()]
    return [(instance, query) for instance, query in pairs if len(query.tables) in SHOTS]


def cases() -> list[tuple[JoinQuery, Cost, str]]:
    """Every query, score and tuning goal that is tried."""
    found: list[tuple[JoinQuery, Cost, str]] = []
    for _, query in small_queries():
        found.append((query, "log", AVERAGE))
        if len(query.tables) <= 4:  # each of these takes several more minutes at five tables
            found += [(query, "c_out", AVERAGE), (query, "log", BEST_ORDER)]
    return found


def position(order: Sequence[int]) -> int:
    """Where an order sits in the list of every answer."""
    return int(sum(bit << place for place, bit in enumerate(order_to_bits(order))))


def order_costs(query: JoinQuery) -> dict[tuple[int, ...], float]:
    """The usual cost, C_out, of every left-deep order."""
    return {
        order: plan_cost(query, left_deep(order)) for order in left_deep_orders(len(query.tables))
    }


def six_digits(value: float) -> str:
    """Six significant digits: far more than matter, and few enough to agree on every machine."""
    return f"{value:.6g}"


def find_angles() -> list[dict[str, Any]]:
    """Search for angles at every depth."""
    records = []
    for query, cost, goal in cases():
        count = len(query.tables)
        problem = Problem.from_qubo(encode(query, cost), count)
        costs = order_costs(query)
        best = min(costs, key=lambda order: costs[order])
        target = position(best) if goal == BEST_ORDER else None
        found: AngleSearch | None = None
        for depth in DEPTHS:
            found = search_angles(problem, depth, STARTS[count], SEED, found, target)
            chances = problem.chances(found.angles)
            assert problem.energies is not None
            mean = float(chances @ problem.energies)
            spread = math.sqrt(float(chances @ (problem.energies - mean) ** 2))
            records.append(
                {
                    "query": query.name,
                    "tables": count,
                    "score": cost,
                    "tuned_for": goal,
                    "depth": depth,
                    "gammas": " ".join(f"{angle:.6f}" for angle in found.angles[:depth]),
                    "betas": " ".join(f"{angle:.6f}" for angle in found.angles[depth:]),
                    # In penalties, without the constant. The lowest possible is alongside.
                    "average_score": six_digits(mean),
                    "lowest_score": six_digits(problem.energies.min()),
                    "starts": found.starts,
                    "evaluations": found.evaluations,
                    "error_of_average_of_1000_runs": six_digits(
                        spread / math.sqrt(RUNS_PER_AVERAGE)
                    ),
                }
            )
            print(records[-1], flush=True)
    return records


def read(name: str, folder: Path = RESULTS) -> list[dict[str, str]]:
    """Read a results file."""
    with (folder / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def angles_of(record: dict[str, str]) -> list[float]:
    """The recorded angles: every gamma, then every beta."""
    return [float(angle) for angle in f"{record['gammas']} {record['betas']}".split()]


def describe(
    chances: Sequence[float], costs: Sequence[float], samples: int = SAMPLES
) -> dict[str, Any]:
    """The exact chances for one way of picking answers, given each valid order's chance."""
    lowest = min(costs)
    one, several = best_of(chances, costs, 1), best_of(chances, costs, samples)
    return {
        "chance_of_best_order": six_digits(one.chance_of_best),
        "chance_of_valid_order": six_digits(1 - one.chance_of_nothing),
        "best_order_share_of_valid": six_digits(one.chance_of_best / (1 - one.chance_of_nothing)),
        "samples_for_99_percent": math.ceil(runs_for_certainty(one.chance_of_best)),
        "best_of_10_is_best_order": six_digits(several.chance_of_best),
        "best_of_10_finds_no_order": six_digits(several.chance_of_nothing),
        "best_of_10_median_cost_ratio": "no order"
        if several.median_cost is None
        else f"{several.median_cost / lowest:.4g}",
    }


def measure(all_shots: Mapping[int, int] = MappingProxyType(SHOTS)) -> list[dict[str, Any]]:
    """Run the Q# circuit for every recorded set of angles, next to two ways of guessing.

    ``all_shots`` says how many runs to make for each number of tables.
    """
    context = Context(project_root=str(ROOT / "quantum/query-optimiser"))
    recorded = read(ANGLES)
    records = []
    for instance, query in small_queries():
        count = len(query.tables)
        costs = order_costs(query)
        orders, lowest = list(costs), min(costs.values())
        shared = {"query": query.name, "tables": count, "qubits": count * (count - 2)}
        fixed = {
            "best_left_deep_cost": round(plan_cost(query, best_plan(query))),
            "duckdb_plan_cost": round(plan_cost(query, tpch.duckdb_plan(instance, query))),
            "qdk_version": version("qdk"),
            "simulator": "qdk.Context sparse state",
        }
        for method, chance in (
            ("random yes/no choices", 1 / 2 ** (count * (count - 2))),
            ("random valid order", 1 / len(orders)),
        ):
            exact = describe([chance] * len(orders), list(costs.values()))
            exact["chance_of_lowest_score"] = six_digits(chance)
            blank = dict.fromkeys(("runs", "runs_best_order", "runs_valid_order"), "")
            blank |= dict.fromkeys(("tens_with_best_order", "tens_with_no_order"), "")
            row = {"method": method, "score": "", "tuned_for": "", "depth": ""}
            records.append(shared | row | exact | blank | fixed)
        for angles in recorded:
            if angles["query"] != query.name:
                continue
            cost: Cost = "log" if angles["score"] == "log" else "c_out"
            problem = Problem.from_qubo(encode(query, cost), count)
            every = problem.chances(angles_of(angles))
            chances = every[[position(order) for order in orders]]
            depth, shots = int(angles["depth"]), all_shots[count]
            answers = sample(context, problem, angles_of(angles), shots, SEED + depth)
            read_back = [bits_to_order(answer, count) for answer in answers.tolist()]
            paid = [math.inf if order is None else costs[order] for order in read_back]
            tens = [min(paid[at : at + SAMPLES]) for at in range(0, shots, SAMPLES)]
            best = lowest * (1 + 1e-9)
            sampled = {
                "runs": shots,
                "runs_best_order": sum(one <= best for one in paid),
                "runs_valid_order": sum(one < math.inf for one in paid),
                "tens_with_best_order": sum(ten <= best for ten in tens),
                "tens_with_no_order": sum(ten == math.inf for ten in tens),
            }
            row = {
                "method": "QAOA",
                "score": cost,
                "tuned_for": angles["tuned_for"],
                "depth": str(depth),
            }
            exact = describe(chances.tolist(), list(costs.values()))
            assert problem.energies is not None
            # What the circuit was asked for. For Q2 the log score prefers a different order.
            exact["chance_of_lowest_score"] = six_digits(every[problem.energies.argmin()])
            records.append(shared | row | exact | sampled | fixed)
    return records


def steps(row: Mapping[str, Any], *, parallel: bool = False) -> int:
    """The time steps of one run, as the estimator counts them.

    The estimator spends one step on every rotation and every measurement, one after another. It
    lets rotations share only the T gates, which take one step each per round of rotations.
    ``parallel`` is a lower limit that also lets each round share its extra step, and measures every
    qubit at once. It ignores the extra hardware this would need.
    """
    rotations, measurements = int(row["rotations"]), int(row["measurements"])
    rounds, t_gates = int(row["rotation_depth"]), int(row["t_gates_per_rotation"])
    if parallel:
        return rounds * (t_gates + 1) + 1
    return rotations + measurements + rounds * t_gates


def one_run(context: Context, tables: int, depth: int) -> LogicalCost:
    """Count the work of one run for a made-up query. Only the number of tables affects it."""
    query = random_query(tables, "star", Random(SEED))
    problem = Problem.from_qubo(encode(query, "log"), tables, simulate=False)
    return circuit_cost(context, problem, depth)


def cost() -> list[dict[str, Any]]:
    """Size one run of the circuit on every hardware profile."""
    context = Context(project_root=str(ROOT / "quantum/query-optimiser"))
    records = []
    for depth in COST_DEPTHS:
        runs = {tables: one_run(context, tables, depth) for tables in COST_TABLES}
        some = {OTHER_BUDGETS_AT: runs[OTHER_BUDGETS_AT]}
        estimates = sweep(runs, PROFILES, ERROR_BUDGET)
        for budget in OTHER_BUDGETS:
            estimates += sweep(some, PROFILES, budget)
        for estimate in estimates:
            row = asdict(estimate)
            tables = row.pop("rows")
            work = runs[tables]
            record = {
                "tables": tables,
                "depth": depth,
                "rotations": work.rotations,
                "rotation_depth": work.rotation_depth,
                "measurements": work.measurements,
                "t_gates_per_rotation": (estimate.t_count - work.t_gates) // work.rotations,
            }
            counted, fewest = steps(record), steps(record, parallel=True)
            ideal = six_digits(estimate.runtime_seconds * fewest / counted)
            record |= {"steps": counted, "steps_if_parallel": fewest}
            records.append(record | row | {"runtime_seconds_if_parallel": ideal})
    return records


def star_query(connection: duckdb.DuckDBPyConnection, tables: int) -> str:
    """Make a small central table with a key to each of the others, and join them all.

    A star is the hardest of the usual shapes for an exact search, because every set of outer
    tables can be joined to the centre first.
    """
    keys = ", ".join(f"(i * {key + 7}) % {10 * key} AS k{key}" for key in range(1, tables))
    connection.execute(f"CREATE OR REPLACE TABLE t0 AS SELECT {keys} FROM range(1000) r(i)")
    for key in range(1, tables):
        connection.execute(
            f"CREATE OR REPLACE TABLE t{key} AS SELECT i AS id FROM range({10 * key}) r(i)"
        )
    names = ", ".join(f"t{table}" for table in range(tables))
    joined = " AND ".join(f"t0.k{key} = t{key}.id" for key in range(1, tables))
    # A filter on the outer tables gives the optimiser a real choice.
    filters = " AND ".join(f"t{key}.id < {5 * key + 3}" for key in range(1, tables))
    return f"SELECT count(*) FROM {names} WHERE {joined} AND {filters}"


def time_planning(
    tables: Sequence[int] = TIMED_TABLES, repeats: int = TIMED_REPEATS
) -> list[dict[str, Any]]:
    """Time DuckDB's join ordering and this project's exact search, each after one warm-up."""
    machine = hardware()
    records = []
    for count in tables:
        query = random_query(count, "star", Random(SEED))
        with duckdb.connect() as connection:
            sql = star_query(connection, count)
            connection.execute("PRAGMA enable_profiling = 'no_output'")
            connection.execute("SET profiling_mode = 'detailed'")

            def duckdb_step(
                connection: duckdb.DuckDBPyConnection = connection, sql: str = sql
            ) -> float:
                connection.execute(sql).fetchall()
                profile = json.loads(connection.get_profiling_information(format="json"))
                return 1000 * float(profile["optimizer_join_order"])

            def exact_step(query: JoinQuery = query) -> float:
                fresh = replace(query)  # so that working out the row counts is timed too
                start = time.perf_counter()
                best_plan(fresh)
                return 1000 * (time.perf_counter() - start)

            steps: dict[str, Callable[[], float]] = {DUCKDB_STEP: duckdb_step, DP_STEP: exact_step}
            for step, once in steps.items():
                times = [once() for _ in range(repeats + 1)][1:]
                records.append(
                    {
                        "tables": count,
                        "step": step,
                        "repeats": repeats,
                        "median_ms": round(statistics.median(times), 4),
                        "fastest_ms": round(min(times), 4),
                        "slowest_ms": round(max(times), 4),
                        **machine,
                    }
                )
    return records


def break_even() -> list[dict[str, Any]]:
    """How many runs fit in the ordinary planning time, and how good each run would have to be.

    ``_if_parallel`` repeats the sum for the lower limit on the time of a run. See ``steps``.
    The angle search is listed separately. It is taken to need as many values as one start did for
    the largest query simulated, which is generous: larger circuits are likely to need more.
    """
    largest = max(SHOTS)
    values = {
        row["depth"]: round(int(row["evaluations"]) / int(row["starts"]))
        for row in read(ANGLES)
        if int(row["tables"]) == largest
    }
    planning = {(int(row["tables"]), row["step"]): float(row["median_ms"]) for row in read(TIMINGS)}
    records = []
    for row in read(COSTS):
        tables = int(row["tables"])
        if tables not in TIMED_TABLES or float(row["error_budget"]) != ERROR_BUDGET:
            continue
        run_ms = 1000 * float(row["runtime_seconds"])
        ideal_ms = 1000 * float(row["runtime_seconds_if_parallel"])
        record: dict[str, Any] = {
            "tables": tables,
            "depth": row["depth"],
            "profile": row["profile"],
            "ms_per_run": six_digits(run_ms),
            "ms_per_run_if_parallel": six_digits(ideal_ms),
        }
        for name, step in (("duckdb", DUCKDB_STEP), ("exact_search", DP_STEP)):
            budget = planning[tables, step]
            record[f"{name}_ms"] = budget
            for suffix, once in (("", run_ms), ("_if_parallel", ideal_ms)):
                needed = chance_needed(budget / once)
                record |= {
                    f"runs_in_{name}_time{suffix}": math.floor(budget / once),
                    f"chance_needed_to_match_{name}{suffix}": "impossible"
                    if needed is None
                    else six_digits(needed),
                }
        search_runs = values[row["depth"]] * RUNS_PER_AVERAGE
        record["angle_search_runs"] = search_runs
        record["angle_search_seconds"] = six_digits(search_runs * run_ms / 1000)
        record["angle_search_seconds_if_parallel"] = six_digits(search_runs * ideal_ms / 1000)
        record["chance_a_random_order_is_best"] = six_digits(2 / math.factorial(tables))
        # The run times come from the hardware costs, so they carry the same version and API.
        record |= {name: row[name] for name in ("qdk_version", "estimator_api")}
        records.append(record)
    return records


def draw(path: Path) -> None:
    """Chance of the best order per sample, and time per run against ordinary planning."""
    from matplotlib.figure import Figure

    from reality_checks.shared.charts import CLASSICAL, COLOURS

    figure = Figure(figsize=(11, 4.8), layout="constrained")
    left, right = figure.subplots(1, 2)
    outcomes = read(OUTCOMES)
    names = list(dict.fromkeys(row["query"] for row in outcomes))
    deepest = str(max(DEPTHS))
    for method, label, colour, marker in (
        ("random valid order", "A valid order picked at random", CLASSICAL, "D"),
        ("QAOA", f"QAOA, {deepest} layers", COLOURS[0], "o"),
        ("random yes/no choices", "Random yes/no choices", COLOURS[1], "x"),
    ):
        chosen = [
            next(
                row
                for row in outcomes
                if (row["query"], row["method"]) == (name, method)
                and row["score"] in ("", "log")
                and row["tuned_for"] in ("", AVERAGE)
                and row["depth"] in ("", deepest)
            )
            for name in names
        ]
        values = [100 * float(row["chance_of_best_order"]) for row in chosen]
        left.plot(names, values, marker, color=colour, label=label, markersize=9)
    tables = {row["query"]: row["tables"] for row in outcomes}
    left.set_xticks(range(len(names)), [f"{name}\n{tables[name]} tables" for name in names])
    ticks = [0.01, 0.1, 1, 10, 100]
    left.set(yscale="log", ylim=(0.002, 150), title="Chance that one sample is the best order")
    left.set_yticks(ticks, [f"{tick:g}%" for tick in ticks])

    timed = read(BREAK_EVEN)
    labels = {"qubit_gate_ns_e4/surface_code": "fast", "qubit_gate_us_e3/surface_code": "slow"}
    for profile, colour, marker in zip(reversed(SHOWN), COLOURS[1::-1], "so", strict=True):
        rows = [row for row in timed if (row["profile"], row["depth"]) == (profile, "1")]
        right.plot(
            [int(row["tables"]) for row in rows],
            [float(row["ms_per_run"]) for row in rows],
            marker=marker,
            color=colour,
            label=f"One QAOA run, 1 layer, {labels[profile]} quantum hardware",
        )
    rows = [row for row in timed if (row["profile"], row["depth"]) == (SHOWN[0], "1")]
    right.plot(
        [int(row["tables"]) for row in rows],
        [float(row["ms_per_run_if_parallel"]) for row in rows],
        linestyle=(0, (6, 2)),
        marker="o",
        markerfacecolor="white",
        color=COLOURS[0],
        label="The same, if rotations run fully side by side",
    )
    for column, label, style, marker in (
        ("exact_search_ms", "Exact search in plain Python (whole job)", "--", "^"),
        ("duckdb_ms", "DuckDB (whole job)", ":", "v"),
    ):
        right.plot(
            [int(row["tables"]) for row in rows],
            [float(row[column]) for row in rows],
            linestyle=style,
            marker=marker,
            color=CLASSICAL,
            label=label,
        )
    right.set(yscale="log", xlabel="Tables to join", title="Time")
    right.set_xticks(TIMED_TABLES)
    times = {0.1: "0.1 ms", 1: "1 ms", 10: "10 ms", 100: "0.1 s", 1000: "1 s", 10000: "10 s"}
    right.set_yticks(list(times), list(times.values()))
    for axes in (left, right):
        axes.minorticks_off()
        axes.grid(alpha=0.25)
        axes.spines[["top", "right"]].set_visible(False)
        axes.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.14), fontsize=9)
    figure.savefig(path, dpi=150)


def main(arguments: Sequence[str] | None = None) -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("angles", "results", "costs", "timings", "compare"))
    parser.add_argument(
        "--output", type=Path, default=RESULTS, help="folder to write to (default: the results)"
    )
    options = parser.parse_args(arguments)
    folder: Path = options.output
    folder.mkdir(parents=True, exist_ok=True)
    if options.step == "angles":
        write(folder / ANGLES, find_angles())
    elif options.step == "results":
        write(folder / OUTCOMES, measure())
    elif options.step == "costs":
        write(folder / COSTS, cost())
    elif options.step == "timings":
        write(folder / TIMINGS, time_planning())
    else:
        write(folder / BREAK_EVEN, break_even())
        draw(folder / CHART)


if __name__ == "__main__":
    main()
