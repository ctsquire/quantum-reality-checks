"""Check the join-order encoding by brute force, and rebuild the committed comparisons."""

from __future__ import annotations

import csv
import json
import math
import sys
from collections.abc import Iterator
from itertools import combinations, permutations
from pathlib import Path
from random import Random
from typing import Any, get_args

import duckdb
import numpy as np
import pytest

from reality_checks.query_optimiser import qubo as qubo_module
from reality_checks.query_optimiser import tpch
from reality_checks.query_optimiser.joins import (
    JoinQuery,
    Plan,
    Shape,
    best_plan,
    has_cross_product,
    is_left_deep,
    leaves,
    left_deep,
    plan_cost,
    random_query,
)
from reality_checks.query_optimiser.qubo import (
    MEASURES,
    Cost,
    PrecisionError,
    all_bits,
    bits_to_order,
    encode,
    order_to_bits,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from join_order import (
    AGREEMENT,
    ENCODINGS,
    INSTANCES,
    PLANS,
    RESULTS,
    TIMINGS,
    check_encodings,
    compare_plans,
    exact_encoding_refuses,
    main,
    measure_agreement,
    read_instances,
    split_by_validity,
)

BENCHMARK = [tpch.to_query(instance) for instance in read_instances()]
RANDOM = [
    random_query(count, shape, Random(seed))
    for count in (3, 4, 5)
    for shape in get_args(Shape)
    for seed in range(3)
]
#: One made-up query is too lopsided for the exact encoding. Refusals have their own tests, and the
#: committed benchmark queries must never be refused.
REFUSED = [query for query in RANDOM if exact_encoding_refuses(query)]
#: Extremes that could upset the penalty: nothing to choose between, and very lopsided tables.
AWKWARD = [
    JoinQuery("all alike", ("a", "b", "c", "d"), (1, 1, 1, 1), {}),
    JoinQuery("no conditions", ("a", "b", "c", "d"), (1, 10**6, 2, 10**5), {}),
    JoinQuery("harsh", ("a", "b", "c", "d"), (10**6,) * 4, {(0, 1): 1e-12, (2, 3): 1e-12}),
    # An invalid answer's log cost can fall far below zero here, and the penalty must cover that.
    JoinQuery("tiny", ("a", "b", "c"), (10**4,) * 3, dict.fromkeys([(0, 1), (0, 2), (1, 2)], 1e-8)),
]
CASES = [
    pytest.param(query, cost, id=f"{query.name}-{len(query.tables)}-{number}-{cost}")
    for number, query in enumerate((*BENCHMARK, *RANDOM, *AWKWARD))
    for cost in get_args(Cost)
    if cost == "log" or (len(query.tables) <= 5 and query not in REFUSED)
]


def slow_cost(query: JoinQuery, order: tuple[int, ...], cost: Cost) -> float:
    """The cost of a left-deep order straight from its definition, sharing no code."""
    total = 0.0
    for joined in range(2, len(order) + 1):
        present = order[:joined]
        rows = math.prod(query.rows[table] for table in present)
        for (a, b), share in query.selectivities.items():
            if a in present and b in present:
                rows *= share
        total += rows if cost == "c_out" else math.log10(rows)
    return total


def every_plan(tables: tuple[int, ...]) -> Iterator[Plan]:
    """Every plan of every shape, ignoring which side of a join is which."""
    if len(tables) == 1:
        yield tables[0]
    first, rest = tables[0], tables[1:]
    for size in range(len(rest)):
        for others in combinations(rest, size):
            left = (first, *others)
            right = tuple(table for table in rest if table not in others)
            for one in every_plan(left):
                for two in every_plan(right):
                    yield (one, two)


@pytest.mark.parametrize(("query", "cost"), CASES)
def test_the_energy_of_every_order_is_its_cost(query: JoinQuery, cost: Cost) -> None:
    qubo = encode(query, cost)
    count = len(query.tables)
    orders = list(permutations(range(count)))
    energies = qubo.energies([order_to_bits(order) for order in orders])
    costs = [slow_cost(query, order, cost) for order in orders]
    # The offset is the stated constant. Rounding error grows with the penalty, not the cost.
    assert energies == pytest.approx(costs, rel=1e-12, abs=qubo.rounding_error)
    # Whatever the rounding, the lowest energy must still belong to a cheapest order.
    assert costs[int(energies.argmin())] == pytest.approx(min(costs), rel=1e-12)


@pytest.mark.parametrize(("query", "cost"), CASES)
def test_every_invalid_assignment_scores_worse_than_every_valid_one(
    query: JoinQuery, cost: Cost
) -> None:
    qubo = encode(query, cost)
    valid, invalid = split_by_validity(qubo, len(query.tables))
    assert len(valid) == math.factorial(len(query.tables)) // 2
    assert len(valid) + len(invalid) == 2 ** len(qubo.choices)
    assert invalid.min() > valid.max()
    # The same gap as the derivation promises, less a little for rounding.
    assert invalid.min() - valid.max() >= 0.99
    exact = plan_cost(query, best_plan(query, MEASURES[cost]), MEASURES[cost])
    assert valid.min() == pytest.approx(exact, rel=1e-12, abs=qubo.rounding_error)


@pytest.mark.parametrize("count", [3, 4, 5])
def test_choices_decode_to_an_order_exactly_when_they_follow_the_rules(count: int) -> None:
    orders = {order_to_bits(order): order for order in permutations(range(count))}
    assert len(orders) == math.factorial(count) // 2
    decoded = 0
    for row in all_bits(count * (count - 2)).astype(int).tolist():
        order = bits_to_order(row, count)
        assert (order is not None) == (tuple(row) in orders)
        if order is not None:
            assert order_to_bits(order) == tuple(row)
            decoded += 1
    assert decoded == len(orders)
    with pytest.raises(ValueError, match="choices"):
        bits_to_order([0], count)


def test_choices_are_labelled_in_order() -> None:
    qubo = encode(BENCHMARK[2], "log")
    assert qubo.choices[0] == "customer is in join 1"
    assert qubo.choices[5] == "orders is in join 2"
    assert len(qubo.choices) == 8


@pytest.mark.parametrize("cost", get_args(Cost))
def test_both_ways_of_listing_energies_and_the_ising_form_agree(cost: Cost) -> None:
    qubo = encode(random_query(4, "cycle", Random(1)), cost)
    bits = all_bits(8)
    energies = qubo.energies(bits)
    rounding = qubo.rounding_error
    assert qubo.every_energy() == pytest.approx(energies, rel=1e-12, abs=rounding)
    ising = qubo.to_ising()
    spins = 1 - 2 * bits
    from_spins = (
        ising.constant + spins @ ising.fields + ((spins @ ising.couplings) * spins).sum(axis=1)
    )
    assert from_spins == pytest.approx(energies, rel=1e-12, abs=rounding)
    assert not np.tril(ising.couplings).any()


@pytest.mark.parametrize("cost", get_args(Cost))
@pytest.mark.parametrize("count", [2, 3, 4, 5, 6])
def test_dynamic_programming_matches_brute_force(count: int, cost: Cost) -> None:
    measure = MEASURES[cost]
    for shape in get_args(Shape):
        if count == 2 and shape == "cycle":
            continue
        query = random_query(count, shape, Random(count))
        plan = best_plan(query, measure)
        order = leaves(plan)
        assert plan == left_deep(order)
        lowest = min(slow_cost(query, order, cost) for order in permutations(range(count)))
        assert slow_cost(query, order, cost) == pytest.approx(lowest)
        assert plan_cost(query, plan, measure) == pytest.approx(lowest)

        bushy = best_plan(query, measure, bushy=True)
        assert sorted(leaves(bushy)) == list(range(count))
        costs = [plan_cost(query, other, measure) for other in every_plan(tuple(range(count)))]
        assert len(costs) == math.prod(range(1, 2 * count - 2, 2))  # (2n - 3)!!
        assert plan_cost(query, bushy, measure) == pytest.approx(min(costs))


@pytest.mark.parametrize("query", [q for q in BENCHMARK if len(q.tables) <= 6])
def test_dynamic_programming_matches_brute_force_on_tpch(query: JoinQuery) -> None:
    count = len(query.tables)
    lowest = min(slow_cost(query, order, "c_out") for order in permutations(range(count)))
    assert plan_cost(query, best_plan(query)) == pytest.approx(lowest)
    any_shape = min(plan_cost(query, plan) for plan in every_plan(tuple(range(count))))
    assert plan_cost(query, best_plan(query, bushy=True)) == pytest.approx(any_shape)


def test_the_condition_q5_leaves_unstated_does_not_change_its_best_order() -> None:
    """Customer and supplier share a country, so each supplier matches 1 customer in 25."""
    query = next(query for query in BENCHMARK if query.name == "Q5")
    customer, supplier, nation = (
        query.tables.index(name) for name in ("customer", "supplier", "nation")
    )

    def true_cost(order: tuple[int, ...]) -> float:
        total = 0.0
        for joined in range(2, 7):
            present = order[:joined]
            hidden = customer in present and supplier in present and nation not in present
            total += query.sizes[sum(1 << t for t in present)] / (25 if hidden else 1)
        return total

    best = min(true_cost(order) for order in permutations(range(6)))
    assert true_cost(leaves(best_plan(query))) == pytest.approx(best)
    assert plan_cost(query, best_plan(query)) == pytest.approx(best)


def large_key_join(random: Random) -> JoinQuery:
    """Five tables of 10,000 to 1,000,000,000 rows, each joined to the next by a key."""
    rows = tuple(float(round(10 ** random.uniform(4, 9))) for _ in range(5))
    shares = {(a, a + 1): 1 / max(rows[a], rows[a + 1]) for a in range(4)}
    return JoinQuery("large", ("a", "b", "c", "d", "e"), rows, shares)


@pytest.mark.parametrize("kind", ["large key joins", "random"])
def test_the_exact_encoding_refuses_whenever_rounding_picks_a_worse_order(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    random = Random(37)
    if kind == "random":
        queries = [random_query(5, shape, random) for shape in get_args(Shape) for _ in range(300)]
    else:
        queries = [large_key_join(random) for _ in range(300)]
    refused = [exact_encoding_refuses(query) for query in queries]
    monkeypatch.setattr(qubo_module, "_check_precision", lambda query, qubo: None)
    orders = list(permutations(range(5)))
    wrong = []
    for query in queries:
        energies = encode(query, "c_out").energies([order_to_bits(order) for order in orders])
        # Leave out the last join. It is the same for every order, and can hide the difference.
        costs = [
            sum(query.sizes[sum(1 << t for t in order[:joined])] for joined in (2, 3, 4))
            for order in orders
        ]
        wrong.append(costs[int(energies.argmin())] > min(costs) * (1 + 1e-12))
    print(f"{kind}: {sum(wrong)} of {len(wrong)} wrong unchecked, {sum(refused)} refused")
    assert any(wrong)
    assert not all(refused)
    if kind == "large key joins":
        # The note quotes these counts. How many go wrong depends on the last digit of each sum,
        # and Python 3.12 began adding floats more carefully: 74 before it and 80 since.
        assert sum(refused) == 271
        assert sum(wrong) in (74, 80)
    assert all(no for bad, no in zip(wrong, refused, strict=True) if bad)


def test_the_refusal_says_what_to_do() -> None:
    assert len(REFUSED) == 1
    query = REFUSED[0]
    with pytest.raises(PrecisionError, match="Use the log cost"):
        encode(query, "c_out")
    assert encode(query, "log").rounding_error < 1e-9


def test_row_counts_that_overflow_are_refused() -> None:
    query = JoinQuery("overflow", ("a", "b", "c", "d", "e"), (1e80,) * 5, {(0, 1): 1e-3})
    with np.errstate(all="ignore"), pytest.raises(PrecisionError):
        encode(query, "c_out")


def test_six_tables_are_beyond_the_exact_encoding() -> None:
    query = random_query(6, "chain", Random(0))
    with pytest.raises(ValueError, match="three to five"):
        encode(query, "c_out")
    with pytest.raises(ValueError, match="only one join order"):
        encode(random_query(2, "chain", Random(0)), "log")
    # Three of six tables: 20 possible row counts, but singles and pairs fix only 15 of them.
    groups = list(combinations(range(6), 3))
    features = [
        [1, *(t in g for t in range(6)), *(set(p) <= set(g) for p in combinations(range(6), 2))]
        for g in groups
    ]
    assert (len(groups), np.linalg.matrix_rank(np.array(features, dtype=float))) == (20, 15)


def test_enumeration_refuses_problems_that_would_fill_memory() -> None:
    with pytest.raises(ValueError, match="too many"):
        encode(random_query(7, "chain", Random(0)), "log").every_energy()


def test_plan_helpers() -> None:
    query = JoinQuery("chain", ("a", "b", "c", "d"), (2, 3, 5, 7), {(0, 1): 0.5, (2, 3): 0.5})
    bushy: Plan = ((0, 1), (2, 3))
    assert query.named(bushy) == "((a b) (c d))"
    assert not is_left_deep(bushy)
    assert is_left_deep((3, (2, (0, 1))))
    assert has_cross_product(query, bushy)
    assert not has_cross_product(query, (0, 1))
    assert plan_cost(query, bushy) == pytest.approx(3 + 17.5 + 52.5)


@pytest.mark.parametrize(
    ("rows", "selectivities", "message"),
    [
        ((1, 2, 3), {}, "each with a row count"),
        ((0, 2), {}, "at least one row"),
        ((1, 2), {(1, 0): 0.5}, "lower number first"),
        ((1, 2), {(0, 1): 0.0}, "above 0"),
    ],
)
def test_bad_queries_are_refused(
    rows: tuple[float, ...], selectivities: dict[tuple[int, int], float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        JoinQuery("bad", ("a", "b"), rows, selectivities)


def tiny_tpch() -> duckdb.DuckDBPyConnection:
    """Three hand-made tables with the names Q3 uses, so that no download is needed."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE customer AS SELECT i AS c_custkey, "
        "CASE WHEN i % 5 = 0 THEN 'BUILDING' ELSE 'OTHER' END AS c_mktsegment FROM range(100) r(i)"
    )
    connection.execute(
        "CREATE TABLE orders AS SELECT i AS o_orderkey, i % 100 AS o_custkey, "
        "DATE '1995-03-01' + CAST(i % 30 AS INTEGER) AS o_orderdate FROM range(1000) r(i)"
    )
    connection.execute(
        "CREATE TABLE lineitem AS SELECT i % 1000 AS l_orderkey, "
        "DATE '1995-03-01' + CAST(i % 40 AS INTEGER) AS l_shipdate FROM range(4000) r(i)"
    )
    return connection


def test_instances_hold_the_estimates_and_plan_duckdb_gives() -> None:
    source = tpch.SOURCES[0]
    with tiny_tpch() as connection:
        instance = json.loads(json.dumps(tpch.make_instance(connection, source)))
        customers = connection.execute(
            "EXPLAIN SELECT * FROM customer WHERE c_mktsegment = 'BUILDING'"
        ).fetchall()[0][1]
        query = tpch.to_query(instance)
        timings = tpch.time_query(connection, source, query, repeats=3)
    assert query.tables == ("customer", "orders", "lineitem")
    assert f"~{instance['tables'][0]['estimated_rows']} row" in customers
    for (a, b), condition in zip([(0, 1), (1, 2)], instance["conditions"], strict=True):
        assert query.sizes[1 << a | 1 << b] == pytest.approx(condition["estimated_rows"])
    plan = tpch.duckdb_plan(instance, query)
    assert is_left_deep(plan)
    assert len(instance["duckdb_joins"]) == 2
    assert sorted(instance["duckdb_joins"][-1]["tables"]) == ["customer", "lineitem", "orders"]
    # Count the joined rows again without SQL.
    orders = {i for i in range(1000) if i % 100 % 5 == 0 and i % 30 < 14}
    assert instance["actual_rows"] == sum(i % 1000 in orders and i % 40 > 14 for i in range(4000))

    assert len({timing.step for timing in timings}) == len(timings) == 5
    for timing in timings:
        assert timing.repeats == 3
        assert 0 <= timing.fastest_ms <= timing.median_ms <= timing.slowest_ms


@pytest.mark.parametrize(
    ("condition", "own_step"),
    [("c_mktsegment LIKE '%BUILD%'", False), ("c_custkey > c_nationkey", True)],
)
def test_table_estimates_include_every_filter(condition: str, own_step: bool) -> None:
    """DuckDB runs some filters while reading the table, and others as a step of their own."""
    source = tpch.Source("filtered", {"customer": condition}, {})
    with tiny_tpch() as connection:
        connection.execute("ALTER TABLE customer ADD COLUMN c_nationkey INTEGER DEFAULT 3")
        sql = source.sql(select="*")
        text = connection.execute(f"EXPLAIN {sql}").fetchall()[0][1]
        rows = tpch.explain(connection, sql).rows
        unfiltered = tpch.explain(connection, "SELECT * FROM customer").rows
    assert ("FILTER" in text) == own_step
    assert unfiltered == 100
    assert rows == 20  # DuckDB assumes that such a filter keeps one row in five


def test_a_plan_that_misses_a_table_is_refused() -> None:
    instance = read_instances()[0]
    query = tpch.to_query(instance)
    with pytest.raises(ValueError, match="each table once"):
        tpch.duckdb_plan(instance | {"duckdb_plan": ["orders", "customer"]}, query)


def committed(name: str) -> list[dict[str, str]]:
    with (RESULTS / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def as_text(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in record.items()} for record in records]


def test_committed_instances_match_the_queries_and_the_pinned_duckdb() -> None:
    recorded = json.loads((RESULTS / INSTANCES).read_text(encoding="utf-8"))
    assert recorded["duckdb_version"] == duckdb.__version__
    assert recorded["scale_factor"] == tpch.SCALE_FACTOR
    assert [(q["name"], q["sql"]) for q in recorded["queries"]] == [
        (source.name, source.sql()) for source in tpch.SOURCES
    ]
    assert {len(query.tables) for query in BENCHMARK} == {3, 4, 5, 6}


def test_committed_results_can_be_rebuilt() -> None:
    instances = read_instances()
    assert as_text(compare_plans(instances)) == committed(PLANS)
    assert as_text(check_encodings(instances)) == committed(ENCODINGS)
    agreement = measure_agreement()
    assert as_text(agreement) == committed(AGREEMENT)
    for row in agreement:
        print(row)
        # Three tables have one free join, so both costs always pick the same order.
        assert row["tables"] > 3 or row["log_choice_is_best"] == row["random_queries"]


def test_compare_command_writes_the_committed_files(tmp_path: Path) -> None:
    main(["compare", "--output", str(tmp_path)])
    for name in (PLANS, ENCODINGS, AGREEMENT):
        assert (tmp_path / name).read_bytes() == (RESULTS / name).read_bytes().replace(
            b"\r\n", b"\n"
        )


def test_committed_timings_come_from_one_ci_run_and_cover_every_query() -> None:
    rows = committed(TIMINGS)
    assert len({row["source"] for row in rows}) == 1
    assert rows[0]["source"].startswith("GitHub Actions run ")
    assert {row["duckdb_version"] for row in rows} == {duckdb.__version__}
    steps = {row["step"] for row in rows}
    assert len(steps) == 5
    assert {(row["query"], row["step"]) for row in rows} == {
        (query.name, step) for query in BENCHMARK for step in steps
    }
    for row in rows:
        times = [float(row[name]) for name in ("fastest_ms", "median_ms", "slowest_ms")]
        assert times == sorted(times)
