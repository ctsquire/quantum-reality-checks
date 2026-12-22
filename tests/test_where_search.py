"""Check the Grover filter against theory on small tables, and rebuild both results files."""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from random import Random
from typing import Any

import pytest
from qdk import Context
from scipy.stats import binom

from reality_checks.data_warehouse.search import attempts_needed, find_match

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from where_search import ESTIMATES, ROOT, SEARCHES, cost, measure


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


@pytest.mark.parametrize(("matches", "steps"), [(1, 0), (1, 1), (1, 2), (1, 3), (3, 1), (3, 2)])
def test_one_search_succeeds_as_often_as_theory_says(
    context: Context, matches: int, steps: int
) -> None:
    """With t matches in N rows, j steps find one with chance sin²((2j + 1)·asin(√(t/N)))."""
    rows, shots = 16, 400
    table = [200] * matches + [50] * (rows - matches)
    context.set_quantum_seed(steps)
    search = context.code.RealityChecks.DataWarehouse.SearchOnce
    hits = sum(table[search(table, 8, 100, False, steps)] > 100 for _ in range(shots))
    expected = math.sin((2 * steps + 1) * math.asin(math.sqrt(matches / rows))) ** 2
    print(f"{matches} of {rows} rows, {steps} steps: {hits / shots:.3f}, theory {expected:.3f}")
    assert abs(hits / shots - expected) <= 4 * math.sqrt(expected * (1 - expected) / shots)


def test_searches_meet_the_promised_success_rate(searches: list[dict[str, Any]]) -> None:
    """At most 1 search in 100 may miss, allowing for luck in 100 runs (one chance in 1,000)."""
    for record in searches:
        missed = record["runs"] - record["correct"]
        assert missed <= binom.ppf(0.999, record["runs"], 0.01), record
        if record["matching_rows"] == 0:
            assert record["found"] == 0


def test_average_calls_stay_within_the_published_bound(searches: list[dict[str, Any]]) -> None:
    bounded = [record for record in searches if record["paper_bound_calls"] != ""]
    assert len(bounded) == 6
    for record in bounded:
        assert record["mean_oracle_calls"] <= record["paper_bound_calls"], record
        assert record["mean_oracle_calls"] > 0, record


def test_search_beats_an_ordinary_scan_for_one_row_in_32(searches: list[dict[str, Any]]) -> None:
    """Count every check, including the ordinary look at each measured row."""
    record = next(r for r in searches if (r["rows"], r["matching_rows"]) == (32, 1))
    assert record["mean_total_checks"] < record["classical_expected_checks"]


def test_searches_reproduce_the_committed_csv(searches: list[dict[str, Any]]) -> None:
    assert as_text(searches) == committed(SEARCHES)


def test_estimates_reproduce_the_committed_csv() -> None:
    assert as_text(cost()) == committed(ESTIMATES)


def test_finds_a_value_below_the_bound(context: Context) -> None:
    result = find_match(context, [9, 8, 1, 9, 12], 5, Random(1), below=True)
    assert result.row == 2


def test_a_table_that_is_not_a_power_of_two_never_returns_a_padded_row(context: Context) -> None:
    result = find_match(context, [9, 8, 7, 9, 12], 5, Random(1), below=True)
    assert result.row is None


@pytest.mark.parametrize("below", [False, True])
def test_spare_addresses_do_not_hide_the_only_match(context: Context, below: bool) -> None:
    # 17 rows use 32 addresses. If the 15 spare ones looked like matches, about 4 in 10 would miss.
    context.set_quantum_seed(17)
    random = Random(17)
    table = [9] * 17
    table[16] = 3 if below else 12
    runs = 100
    found = sum(
        find_match(context, table, 5 if below else 10, random, below=below).row == 16
        for _ in range(runs)
    )
    assert runs - found <= binom.ppf(0.999, runs, 0.01)


@pytest.mark.parametrize("rows", [2, 8, 32, 64])
def test_attempts_needed_is_the_smallest_safe_number(rows: int) -> None:
    """Recompute the worst miss chance term by term, without the closed formula."""

    def worst_miss(attempts: int) -> float:
        worst = 0.0
        for matches in range(1, rows):
            angle, missed, limit = math.asin(math.sqrt(matches / rows)), 1.0, 1.0
            for _ in range(attempts):
                choices = math.ceil(limit)
                hits = [math.sin((2 * j + 1) * angle) ** 2 for j in range(choices)]
                missed *= 1 - sum(hits) / choices
                limit = min(1.2 * limit, math.sqrt(rows))
            worst = max(worst, missed)
        return worst

    needed = attempts_needed(rows, 0.01)
    assert worst_miss(needed) <= 0.01 < worst_miss(needed - 1)


def test_attempts_needed_rejects_impossible_promises() -> None:
    with pytest.raises(ValueError, match="chance of a miss"):
        attempts_needed(8, 0)


@pytest.mark.parametrize(
    ("table", "bound"), [([1], 0), ([], 0), ([1, -1], 0), ([1, 2], -1), ([1, 2**62], 0)]
)
def test_rejects_invalid_input(context: Context, table: list[int], bound: int) -> None:
    with pytest.raises(ValueError, match=r"two rows|unsigned"):
        find_match(context, table, bound, Random(0))
