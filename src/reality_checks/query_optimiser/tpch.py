"""Take join problems from the TPC-H benchmark, using DuckDB's own row estimates.

TPC-H is a standard set of business questions over made-up sales data. Only the part of each
question that joins and filters tables is kept, because that is all a join order affects.
"""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any, TypeAlias

import duckdb

from reality_checks.query_optimiser.joins import JoinQuery, Plan, best_plan, leaves

#: A plan with table names, in the form JSON stores it: a name, or a list of two plans.
NamedPlan: TypeAlias = str | list["NamedPlan"]

SCALE_FACTOR = 1  # about 6 million order lines
REPEATS = 9


@dataclass(frozen=True)
class Source:
    """Tables with their filters (empty for none), and the conditions that link them."""

    name: str
    tables: dict[str, str]
    conditions: dict[tuple[str, str], str]

    def sql(self, *only: str, select: str = "count(*)") -> str:
        """The query, or the part of it that touches ``only`` these tables."""
        kept = only or tuple(self.tables)
        clauses = [self.tables[table] for table in kept if self.tables[table]]
        clauses += [text for pair, text in self.conditions.items() if set(pair) <= set(kept)]
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return f"SELECT {select} FROM {', '.join(kept)}{where}"


CUSTOMER_ORDERS = {("customer", "orders"): "c_custkey = o_custkey"}
ORDER_LINES = {("orders", "lineitem"): "l_orderkey = o_orderkey"}

#: TPC-H questions with three to six tables. Q18 is left out because it joins the same three tables
#: as Q3, and its only filter is a subquery, which is not kept here. Q9 is left out because its
#: conditions imply two more (such as `ps_suppkey = s_suppkey`) that DuckDB uses and a plain
#: product of selectivities would miss. In Q5, `c_nationkey = s_nationkey` is written as the
#: equivalent `c_nationkey = n_nationkey`, which is how DuckDB runs it. Q7 keeps one of its two
#: country pairings, and `nation2` is a real copy of the nation table.
SOURCES = (
    Source(
        "Q3",
        {
            "customer": "c_mktsegment = 'BUILDING'",
            "orders": "o_orderdate < DATE '1995-03-15'",
            "lineitem": "l_shipdate > DATE '1995-03-15'",
        },
        CUSTOMER_ORDERS | ORDER_LINES,
    ),
    Source(
        "Q11",
        {"partsupp": "", "supplier": "", "nation": "n_name = 'GERMANY'"},
        {
            ("partsupp", "supplier"): "ps_suppkey = s_suppkey",
            ("supplier", "nation"): "s_nationkey = n_nationkey",
        },
    ),
    Source(
        "Q10",
        {
            "customer": "",
            "orders": "o_orderdate >= DATE '1993-10-01' AND o_orderdate < DATE '1994-01-01'",
            "lineitem": "l_returnflag = 'R'",
            "nation": "",
        },
        CUSTOMER_ORDERS | ORDER_LINES | {("customer", "nation"): "c_nationkey = n_nationkey"},
    ),
    Source(
        "Q21",
        {
            "supplier": "",
            "lineitem": "l_receiptdate > l_commitdate",
            "orders": "o_orderstatus = 'F'",
            "nation": "n_name = 'SAUDI ARABIA'",
        },
        ORDER_LINES
        | {
            ("supplier", "lineitem"): "s_suppkey = l_suppkey",
            ("supplier", "nation"): "s_nationkey = n_nationkey",
        },
    ),
    Source(
        "Q2",
        {
            "part": "p_size = 15 AND p_type LIKE '%BRASS'",
            "supplier": "",
            "partsupp": "",
            "nation": "",
            "region": "r_name = 'EUROPE'",
        },
        {
            ("part", "partsupp"): "p_partkey = ps_partkey",
            ("supplier", "partsupp"): "s_suppkey = ps_suppkey",
            ("supplier", "nation"): "s_nationkey = n_nationkey",
            ("nation", "region"): "n_regionkey = r_regionkey",
        },
    ),
    Source(
        "Q5",
        {
            "customer": "",
            "orders": "o_orderdate >= DATE '1994-01-01' AND o_orderdate < DATE '1995-01-01'",
            "lineitem": "",
            "supplier": "",
            "nation": "",
            "region": "r_name = 'ASIA'",
        },
        CUSTOMER_ORDERS
        | ORDER_LINES
        | {
            ("lineitem", "supplier"): "l_suppkey = s_suppkey",
            ("customer", "nation"): "c_nationkey = n_nationkey",
            ("supplier", "nation"): "s_nationkey = n_nationkey",
            ("nation", "region"): "n_regionkey = r_regionkey",
        },
    ),
    Source(
        "Q7",
        {
            "supplier": "",
            "lineitem": "l_shipdate BETWEEN DATE '1995-01-01' AND DATE '1996-12-31'",
            "orders": "",
            "customer": "",
            "nation": "nation.n_name = 'FRANCE'",
            "nation2": "nation2.n_name = 'GERMANY'",
        },
        CUSTOMER_ORDERS
        | ORDER_LINES
        | {
            ("supplier", "lineitem"): "s_suppkey = l_suppkey",
            ("supplier", "nation"): "s_nationkey = nation.n_nationkey",
            ("customer", "nation2"): "c_nationkey = nation2.n_nationkey",
        },
    ),
)


def load(scale_factor: float = SCALE_FACTOR) -> duckdb.DuckDBPyConnection:
    """Generate the TPC-H tables in memory. The first use downloads DuckDB's tpch extension."""
    connection = duckdb.connect()
    connection.install_extension("tpch")
    connection.load_extension("tpch")
    connection.execute(f"CALL dbgen(sf = {scale_factor})")
    connection.execute("CREATE TABLE nation2 AS FROM nation")
    return connection


@dataclass(frozen=True)
class Step:
    """One join or table read in a DuckDB plan: what it covers, and its estimated rows."""

    plan: NamedPlan
    rows: int
    joins: tuple[dict[str, Any], ...] = ()  # each join's tables and estimated rows


def _step(node: dict[str, Any]) -> Step:
    """Reduce a node of DuckDB's EXPLAIN output to its joins."""
    inputs = [_step(child) for child in node["children"]]
    details = node["extra_info"]
    rows = int(details.get("Estimated Cardinality", 0))
    if not inputs:
        return Step(details["Table"].rsplit(".", 1)[-1], rows)
    if len(inputs) == 1:  # a filter or a column selection
        return Step(inputs[0].plan, rows or inputs[0].rows, inputs[0].joins)
    first, second = inputs
    plan: NamedPlan = [first.plan, second.plan]
    join = {"tables": _names(plan), "estimated_rows": rows}
    return Step(plan, rows, (*first.joins, *second.joins, join))


def _names(plan: NamedPlan) -> list[str]:
    return [plan] if isinstance(plan, str) else [name for side in plan for name in _names(side)]


def explain(connection: duckdb.DuckDBPyConnection, sql: str) -> Step:
    """Ask DuckDB how it would run a query, without running it."""
    row = connection.execute(f"EXPLAIN (FORMAT json) {sql}").fetchone()
    if row is None:
        raise RuntimeError("DuckDB returned no plan.")
    return _step(json.loads(row[1])[0])


def _count(connection: duckdb.DuckDBPyConnection, source: Source) -> int:
    row = connection.execute(source.sql()).fetchone()
    if row is None:
        raise RuntimeError(f"{source.name} returned nothing.")
    return int(row[0])


def make_instance(connection: duckdb.DuckDBPyConnection, source: Source) -> dict[str, Any]:
    """Record DuckDB's estimates for each table and each pair, and the plan it picks.

    No estimate is changed here. ``actual_rows`` is the true size of the full join, for comparison.
    """
    whole = explain(connection, source.sql())
    return {
        "name": source.name,
        "sql": source.sql(),
        "tables": [
            {
                "name": table,
                "filter": condition,
                "estimated_rows": explain(connection, source.sql(table, select="*")).rows,
            }
            for table, condition in source.tables.items()
        ],
        "conditions": [
            {
                "tables": list(pair),
                "condition": condition,
                "estimated_rows": explain(connection, source.sql(*pair, select="*")).rows,
            }
            for pair, condition in source.conditions.items()
        ],
        "duckdb_plan": whole.plan,
        "duckdb_joins": list(whole.joins),
        "actual_rows": _count(connection, source),
    }


def to_query(instance: dict[str, Any]) -> JoinQuery:
    """Turn a recorded instance into a join problem.

    A condition's selectivity is DuckDB's estimate for that pair ÷ the number of row pairs.
    """
    tables = tuple(table["name"] for table in instance["tables"])
    rows = tuple(float(table["estimated_rows"]) for table in instance["tables"])
    selectivities = {}
    for condition in instance["conditions"]:
        a, b = sorted(tables.index(name) for name in condition["tables"])
        selectivities[a, b] = condition["estimated_rows"] / (rows[a] * rows[b])
    return JoinQuery(instance["name"], tables, rows, selectivities)


def duckdb_plan(instance: dict[str, Any], query: JoinQuery) -> Plan:
    """The plan DuckDB picked, with table numbers in place of names."""

    def numbered(plan: NamedPlan) -> Plan:
        if isinstance(plan, str):
            return query.tables.index(plan)
        return numbered(plan[0]), numbered(plan[1])

    plan = numbered(instance["duckdb_plan"])
    if sorted(leaves(plan)) != list(range(len(query.tables))):
        raise ValueError(f"The recorded plan for {query.name} does not use each table once.")
    return plan


@dataclass(frozen=True)
class Timing:
    """Repeated timings of one step for one query."""

    query: str
    tables: int
    step: str
    repeats: int
    median_ms: float
    fastest_ms: float
    slowest_ms: float


def _milliseconds(action: Callable[[], object]) -> float:
    start = time.perf_counter()
    action()
    return 1000 * (time.perf_counter() - start)


def time_query(
    connection: duckdb.DuckDBPyConnection,
    source: Source,
    query: JoinQuery,
    repeats: int = REPEATS,
) -> list[Timing]:
    """Time DuckDB's planning and running, and this package's exact search, after one warm-up."""
    sql = source.sql()

    def join_order_step() -> float:
        """DuckDB's own measurement of just the join-order part of planning."""
        connection.execute("PRAGMA enable_profiling = 'no_output'")
        connection.execute("SET profiling_mode = 'detailed'")
        connection.execute(sql).fetchall()
        profile = json.loads(connection.get_profiling_information(format="json"))
        connection.execute("PRAGMA disable_profiling")
        return 1000 * float(profile["optimizer_join_order"])

    steps: dict[str, Callable[[], float]] = {
        "DuckDB chooses the join order": join_order_step,
        "DuckDB plans the query (EXPLAIN)": lambda: _milliseconds(
            lambda: connection.execute(f"EXPLAIN {sql}").fetchall()
        ),
        "DuckDB plans and runs the query": lambda: _milliseconds(
            lambda: connection.execute(sql).fetchall()
        ),
        # `replace` makes a fresh copy, so that working out the row counts is timed too.
        "Python finds the best left-deep order": lambda: _milliseconds(
            lambda: best_plan(replace(query))
        ),
        "Python finds the best plan of any shape": lambda: _milliseconds(
            lambda: best_plan(replace(query), bushy=True)
        ),
    }
    return [
        _summary(query, step, [measure() for _ in range(repeats + 1)][1:])
        for step, measure in steps.items()
    ]


def _summary(query: JoinQuery, step: str, times: Sequence[float]) -> Timing:
    return Timing(
        query=query.name,
        tables=len(query.tables),
        step=step,
        repeats=len(times),
        median_ms=round(statistics.median(times), 4),
        fastest_ms=round(min(times), 4),
        slowest_ms=round(max(times), 4),
    )


def timings(connection: duckdb.DuckDBPyConnection, queries: Sequence[JoinQuery]) -> list[Any]:
    """Time every benchmark query."""
    sources = {source.name: source for source in SOURCES}
    return [
        asdict(timing)
        for query in queries
        for timing in time_query(connection, sources[query.name], query)
    ]
