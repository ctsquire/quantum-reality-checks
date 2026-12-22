"""Check quantum minimum finding and its step limit, and rebuild all three results files."""

from __future__ import annotations

import csv
import math
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest
from qdk import Context

from reality_checks.data_warehouse import minimum
from reality_checks.data_warehouse.minimum import (
    STEPS_PER_ROOT,
    chance_right,
    find_minimum,
    step_budget,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from minimum_finding import (
    CASES,
    ESTIMATES,
    LIMITS,
    SEARCHES,
    cost,
    limits,
    measure,
    small_table,
    steps_to_reach,
)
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


def test_calls_stay_within_the_step_limit(searches: list[dict[str, Any]]) -> None:
    for record in searches:
        assert 0 < record["mean_calls_to_reach_answer"] <= record["mean_oracle_calls"]
        assert record["step_limit"] == step_budget(record["rows"])
        assert 0.8 * record["step_limit"] < record["mean_oracle_calls"] <= record["step_limit"]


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


def test_no_budget_allows_only_measurements_with_no_steps(context: Context) -> None:
    result = find_minimum(context, [5, 4, 3, 2], Random(0), budget=0)
    assert (result.oracle_calls, result.calls_to_reach) == (0, 0)
    assert result.value == [5, 4, 3, 2][result.row]


def test_spends_the_budget_but_no_more(context: Context) -> None:
    # Every row ties, so nothing beats the first. The last try that does not fit takes 1 or 2 steps.
    for seed in range(5):
        result = find_minimum(context, [5] * 8, Random(seed))
        assert step_budget(8) - 2 < result.oracle_calls + 1 <= step_budget(8) + 1


# --- The step limit -------------------------------------------------------------------------------


@pytest.mark.parametrize("bits", range(1, 12))
def test_the_step_limit_keeps_the_promise_on_every_table(bits: int) -> None:
    chance = chance_right(2**bits, step_budget(2**bits))
    print(f"{2**bits} places: right at least {chance:.1%} of the time")
    assert chance >= 0.5


@pytest.mark.parametrize("bits", [16, 24, 40, 60])
def test_the_step_limit_is_enough_on_big_tables_but_not_generous(bits: int) -> None:
    """Dürr & Høyer's 22.5·√N would be right every time here, so charging it must fail."""
    used = steps_to_reach(2**bits, 10_000, 1, np.random.default_rng(bits))
    right = float(np.mean(used <= step_budget(2**bits)))
    print(f"2^{bits} places: right {right:.1%} of the time")
    assert 0.5 + 4 * 0.005 < right < 0.7
    # The limit is also close to the average needed, which is how WHERE is charged.
    assert np.mean(used) < step_budget(2**bits) < 1.3 * np.mean(used)


def test_the_average_is_below_the_published_limits() -> None:
    """The exact average on 4,096 places, against the sums that the note quotes."""
    better, places = np.arange(1, 4096), 4096
    # Boyer et al.: at most (9/2)·N/(2√((N - t)t)) steps to find one of t, for t up to 3N/4.
    first = better[better <= 3 * places / 4]
    angles, still = np.arcsin(np.sqrt(first / places)), np.ones(first.size)
    average, limit = np.zeros(first.size), 1.0
    while still.max() > 1e-9:
        choices = math.ceil(limit)
        average += still * (choices - 1) / 2
        still *= 0.5 + np.sin(4 * choices * angles) / (4 * choices * np.sin(2 * angles))
        limit = min(1.2 * limit, math.sqrt(places))
    assert (average <= 4.5 * places / (2 * np.sqrt((places - first) * first))).all()
    # A place with t better ones is reached with chance 1/(t + 1). The sum is 1.86, not 2.5.
    many = np.arange(1, 10**6)
    total = float(np.sum(1 / ((many + 1) * np.sqrt(many)))) + 2 / math.sqrt(10**6)
    assert total == pytest.approx(1.86, abs=0.005)
    assert 2 * 9 / 4 * total == pytest.approx(8.4, abs=0.05)
    used = steps_to_reach(places, 20_000, 1, np.random.default_rng(1))
    assert np.mean(used) == pytest.approx(float(np.sum(average / (first + 1))), rel=0.05)


def drawn_from_theory(random: Random) -> Callable[..., Callable[[int], int]]:
    """Stand in for the circuit: draw each measured block from its exact chance."""

    def block_search(
        context: Context, values: Sequence[int], width: int, bound: int, below: bool, size: int
    ) -> Callable[[int], int]:
        blocks = np.reshape(values, (-1, size)).min(axis=1)
        better, others = np.flatnonzero(blocks < bound), np.flatnonzero(blocks >= bound)
        angle = math.asin(math.sqrt(len(better) / len(blocks)))

        def once(steps: int) -> int:
            hit = random.random() < math.sin((2 * steps + 1) * angle) ** 2
            return int(random.choice(better if hit and len(better) else others))

        return once

    return block_search


@pytest.mark.parametrize(
    ("rows", "block_rows", "values"),
    [
        pytest.param(1024, 1, 10**9, id="full table"),
        pytest.param(700, 1, 10**9, id="part-filled table"),
        pytest.param(1024, 1, 300, id="repeated values"),
        pytest.param(4096, 4, 10**9, id="blocks"),
        pytest.param(2049, 4, 10**9, id="blocks, one row in the last"),
        pytest.param(3000, 4, 500, id="part-filled blocks, repeated values"),
    ],
)
def test_the_running_search_is_right_as_often_as_worked_out(
    monkeypatch: pytest.MonkeyPatch, rows: int, block_rows: int, values: int
) -> None:
    """Run the real loop on 1,024 places, which is too many for the simulator to do often."""
    random, runs = Random(rows), 600
    monkeypatch.setattr(minimum, "block_search", drawn_from_theory(random))
    right = 0
    for _ in range(runs):
        table = [random.randrange(values) for _ in range(rows)]
        result = find_minimum(None, table, random, block_rows=block_rows)
        assert table[result.row] == result.value
        assert result.oracle_calls <= step_budget(1024)
        right += result.value == min(table)
    expected = chance_right(1024, step_budget(1024))
    error = 4 * math.sqrt(expected * (1 - expected) / runs)
    print(f"Right in {right} of {runs} runs; at least {expected:.1%} expected")
    assert right / runs >= expected - error
    if values == 10**9 and rows in (1024, 4096):  # full, and all values differ
        assert right / runs == pytest.approx(expected, abs=error)


def test_chance_right_grows_with_the_steps_allowed() -> None:
    chances = [chance_right(256, steps) for steps in (0, 10, 20, 44, 88)]
    assert chances == sorted(chances)
    assert chances[0] < 0.2
    assert chances[-1] > 0.99
    with pytest.raises(ValueError, match="two places"):
        chance_right(1, 5)


def test_step_limits_reproduce_the_committed_csv() -> None:
    """Shares may differ in the last digit between versions, so they are compared loosely."""
    rebuilt, saved = as_text(limits()), committed(LIMITS)
    shares = [name for name in saved[0] if "right" in name or "mean" in name]
    assert len(rebuilt) == len(saved)
    for new, old in zip(rebuilt, saved, strict=True):
        assert {k: v for k, v in new.items() if k not in shares} == {
            k: v for k, v in old.items() if k not in shares
        }
        for name in shares:
            assert bool(new[name]) == bool(old[name])
            if old[name]:
                assert float(new[name]) == pytest.approx(float(old[name]), rel=0.03)
        assert float(old["chance_right"]) >= 0.5


# --- The note -------------------------------------------------------------------------------------

NOTE = ROOT / "experiments/data-warehouse/notes/minimum-finding.md"


def test_the_note_matches_the_results() -> None:
    text = " ".join(NOTE.read_text(encoding="utf-8").split())
    names = {
        "random": "Random amounts",
        "duplicates": "Many equal amounts",
        "first": "Minimum in the first row",
        "last": "Minimum in the last row",
    }
    found = committed(SEARCHES)
    claims = [
        f"| {names[r['table']]} | {r['rows']} | {r['correct']} of {r['runs']} | "
        f"{r['mean_oracle_calls']} | {r['step_limit']} |"
        for r in found
        if r["table"] == "random" or r["rows"] == "16"
    ]
    correct, runs = (sum(int(r[name]) for r in found) for name in ("correct", "runs"))
    claims.append(f"It got {correct} of {runs} runs right")
    biggest = found[-1]
    checks, looks = (float(biggest[f"mean_{name}"]) for name in ("oracle_calls", "attempts"))
    claims.append(
        f"used {float(biggest['mean_total_checks']):.0f} on average: {checks:.0f} checks by the "
        f"quantum filter and {looks:.0f} ordinary looks"
    )
    costs = [
        float(r["runtime_seconds"])
        for r in committed(ESTIMATES)
        if (r["rows"], r["profile"]) == ("4096", "qubit_gate_ns_e4/surface_code")
    ]
    claims.append(
        f"{costs[0]:.0f} seconds with real table reads, or {costs[1]:.2g} seconds if "
        "reads were free"
    )
    played = {r["places"]: r for r in committed(LIMITS) if r["table"] == "all different"}
    exact = {r["places"]: r for r in committed(LIMITS) if r["method"] == "worked out exactly"}
    played["4096"] = {**played["4096"], "chance_right": exact["4096"]["chance_right"]}
    for places, name in ((2**12, "4,096"), (2**20, "2^20"), (2**40, "2^40"), (2**60, "2^60")):
        row = played[str(places)]
        shares = (float(row[f"chance_right{end}"]) for end in ("", "_with_twice_the_steps"))
        claims.append(
            f"| {name} | {int(row['step_limit']):,} | " + " | ".join(f"{s:.0%}" for s in shares)
        )
    big = played[str(2**40)]
    claims += [
        f"We allow {STEPS_PER_ROOT} × √N steps",
        f"about {float(big['steps_per_root_to_be_right_99%']):.1f} × √N steps",
        "It is 2.68 × √N for a big table",
    ]
    assert [claim for claim in claims if claim not in text] == []
    assert float(big["mean_steps_to_reach_per_root"]) == pytest.approx(2.68, abs=0.02)
    tied = [r for r in committed(LIMITS) if r["table"] == "each value ten times"]
    assert min(float(r["chance_right"]) for r in tied) > 0.99
    # The old answers must not come back. Links hold run numbers, so leave them out.
    assert not re.search(r"137|138|207", re.sub(r"https?://\S+", "", text))


@pytest.mark.parametrize("table", [[], [1], [1, -1], [1, 2**62]])
def test_rejects_invalid_tables(context: Context, table: list[int]) -> None:
    with pytest.raises(ValueError, match=r"two rows|unsigned"):
        find_minimum(context, table, Random(0))
