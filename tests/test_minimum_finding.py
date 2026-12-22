"""Check quantum minimum finding on small tables, and rebuild both results files."""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from random import Random
from typing import Any

import pytest
from qdk import Context

from reality_checks.data_warehouse.minimum import find_minimum, step_budget

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from minimum_finding import CASES, ESTIMATES, SEARCHES, cost, measure, small_table
from where_search import ROOT


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/data-warehouse"))


@pytest.fixture(scope="module")
def searches() -> list[dict[str, Any]]:
    return measure()


def as_text(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in record.items()} for record in records]


def committed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def test_finds_the_minimum_at_least_as_often_as_promised(searches: list[dict[str, Any]]) -> None:
    assert [(r["rows"], r["table"]) for r in searches] == list(CASES)
    for record in searches:
        print(f"{record['rows']} rows, {record['table']}: {record['correct']}/{record['runs']}")
        assert record["correct"] / record["runs"] >= record["promised_share_correct"]


def test_average_calls_stay_within_the_published_bound(searches: list[dict[str, Any]]) -> None:
    for record in searches:
        assert 0 < record["mean_calls_to_reach_answer"] <= record["mean_oracle_calls"]
        assert record["mean_oracle_calls"] <= record["paper_step_budget"]
        # Most of the budget goes on Grover steps: the paper's leading term, 22.5·√N.
        assert record["mean_oracle_calls"] == pytest.approx(record["paper_leading_term"], rel=0.25)


def test_searches_reproduce_the_committed_csv(searches: list[dict[str, Any]]) -> None:
    assert as_text(searches) == committed(SEARCHES)


def test_estimates_reproduce_the_committed_csv() -> None:
    assert as_text(cost()) == committed(ESTIMATES)


def test_small_tables_are_what_they_claim() -> None:
    random = Random(0)
    for _ in range(20):
        first, last = (small_table(8, kind, random) for kind in ("first", "last"))
        assert (first.index(min(first)), last.index(min(last))) == (0, 7)
        assert len(set(small_table(8, "duplicates", random))) < 8


def test_table_that_is_not_a_power_of_two(context: Context) -> None:
    context.set_quantum_seed(9)
    random = Random(9)
    results = [find_minimum(context, [9, 7, 8, 6, 3], random) for _ in range(20)]
    assert all(0 <= result.row < 5 for result in results)
    assert sum(result.value == 3 for result in results) >= 10


def test_no_budget_returns_the_random_starting_row(context: Context) -> None:
    result = find_minimum(context, [5, 4, 3, 2], Random(0), budget=0)
    assert (result.oracle_calls, result.attempts, result.calls_to_reach) == (0, 0, 0)
    assert result.value == [5, 4, 3, 2][result.row]


def test_spends_the_budget_but_no_more(context: Context) -> None:
    # Every row ties, so there is one threshold: log₂8 = 3 to start, then only Grover steps.
    for seed in range(5):
        result = find_minimum(context, [5] * 8, Random(seed))
        assert step_budget(8) - 3 - 3 < result.oracle_calls <= step_budget(8) - 3


def test_budget_is_the_published_one() -> None:
    assert step_budget(16) == pytest.approx(22.5 * 4 + 1.4 * 16)
    assert step_budget(1024) == pytest.approx(22.5 * math.sqrt(1024) + 140)


@pytest.mark.parametrize("table", [[], [1], [1, -1], [1, 2**62]])
def test_rejects_invalid_tables(context: Context, table: list[int]) -> None:
    with pytest.raises(ValueError, match=r"two rows|unsigned"):
        find_minimum(context, table, Random(0))
