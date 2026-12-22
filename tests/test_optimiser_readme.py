"""Check every number in the query-optimiser README against the committed results files."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from qaoa_join_order import (
    AVERAGE,
    BEST_ORDER,
    BREAK_EVEN,
    COSTS,
    DEPTHS,
    OUTCOMES,
    ROOT,
    SAMPLES,
    read,
)
from test_join_order import committed
from test_kpi_readme import plain, unknown_numbers
from test_qaoa import FAST, NOTE, QUERIES, milliseconds, percent, waiting

Row = dict[str, str]
FOLDER = ROOT / "experiments/query-optimiser"
README = FOLDER / "README.md"
QUBO_NOTE = FOLDER / "notes/join-order-qubo.md"
BEST = "chance_of_best_order"
IDEAL = "_if_parallel"
SIZES = ("4", "10", "18")
WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}

#: Numbers in the README that are settings, definitions, formulas or facts from other papers.
NOT_OUR_RESULTS = (
    "for 4 to 18 tables",
    "from 4 to 18 tables",
    "for up to 18 tables",
    "At 18 tables, ",
    "quicker at 18 tables than at 10",
    "joins two at a time",
    "starts with two tables",
    "QAOA has five layers here",
    "with four or more tables",
    "random picks with four tables",
    "| Ten tries: random valid order | Ten tries: QAOA |",
    "thousands of queries",
    "swapping the first two tables",
    "only multiply two choices",
    "For 18 tables the program",
    "chance at 18 is unknown",
    "(2023)",
    "(2026)",
    "(2025)",
    "up to 50 tables",
    "with 3 and 4 tables",
    "up to about 5 times more common",
    "n × (n − 2) qubits",
    "n! ÷ 2",
    "being 99% sure takes ln(0.01) ÷ ln(1 − p) tries",
    "Python 3.10 to 3.13",
)


def pick(rows: list[Row], /, **wanted: str) -> Row:
    """The only row with these values."""
    (found,) = [row for row in rows if all(row[key] == value for key, value in wanted.items())]
    return found


def qaoa(query: str, depth: int = 5, tuned_for: str = AVERAGE) -> Row:
    return pick(
        read(OUTCOMES),
        query=query,
        method="QAOA",
        score="log",
        depth=str(depth),
        tuned_for=tuned_for,
    )


def guess(query: str, method: str = "random valid order") -> Row:
    return pick(read(OUTCOMES), query=query, method=method)


def timed(tables: str) -> Row:
    return pick(read(BREAK_EVEN), tables=tables, depth="1", profile=FAST)


def chance_table() -> list[str]:
    assert SAMPLES == 10  # "Ten tries"
    assert max(DEPTHS) == 5
    lines = [
        "| Query | Tables | One try: random valid order | One try: QAOA "
        "| Ten tries: random valid order | Ten tries: QAOA |",
        "|---|---|---|---|---|---|",
    ]
    for name, query in QUERIES.items():
        ways = (guess(name), qaoa(name))
        cells = [
            name,
            str(len(query.tables)),
            *(percent(way[BEST]) for way in ways),
            *(percent(way["best_of_10_is_best_order"]) for way in ways),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return [" ".join(lines)]


def time_table() -> list[str]:
    lines = [
        "| Tables | DuckDB | Exact search | One QAOA run | Finding the angles "
        "| Finding the angles, ideal case |",
        "|---|---|---|---|---|---|",
    ]
    for tables in SIZES:
        row = timed(tables)
        times = [row[key] for key in ("duckdb_ms", "exact_search_ms", "ms_per_run")]
        cells = [
            tables,
            *(milliseconds(float(time)) for time in times),
            waiting(float(row["angle_search_seconds"])),
            waiting(float(row["angle_search_seconds" + IDEAL])),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return [" ".join(lines)]


#: Checked by ``test_the_comparison_with_random_picks_holds``.
COMPARISON = (
    "With three tables it found the best order more often than picking",
    "With four it was about the same, and with five about half as good",
)


def prose() -> list[str]:
    """Every other phrase that quotes a result."""
    plans, sizes = committed("join-order-plans.csv"), committed("join-order-encodings.csv")
    choosing = [
        float(row["median_ms"])
        for row in committed("join-order-timings.csv")
        if row["step"] == "DuckDB chooses the join order"
    ]
    assert 0.2 < max(choosing) < 0.3
    ratios = [float(row["duckdb_cost"]) / float(row["best_any_shape_cost"]) for row in plans]
    assert len(plans) == len(choosing)
    every = WORDS[len(plans)]
    best_plans = WORDS[sum(ratio == 1 for ratio in ratios)]
    best_scores = WORDS[sum(row["log_choice_is_best"] == "True" for row in plans)]
    tried = WORDS[len(QUERIES)]
    most_joined = WORDS[max(len(query.tables) for query in QUERIES.values())]
    planning = {row["tables"]: float(row["duckdb_ms"]) for row in read(BREAK_EVEN)}
    # The switch itself is in DuckDB's source code, which the note links to.
    assert planning["12"] < planning["18"] < planning["10"]
    orders = {row["tables"]: row["valid_assignments"] for row in sizes if row["cost"] == "log"}
    qubits = {row["tables"]: row["qubits"] for row in sizes if row["cost"] == "log"}
    for tables, count in orders.items():
        assert int(count) == math.factorial(int(tables)) / 2
        assert int(qubits[tables]) == int(tables) * (int(tables) - 2)
    tables_checked = sorted(int(row["tables"]) for row in plans)
    five = pick(plans, query="Q2")
    measured, large = qaoa("Q10"), timed("18")
    machine = pick(read(COSTS), tables="18", depth="1", profile=FAST, error_budget="0.01")
    assert int(large["runs_in_duckdb_time"]) <= int(large["runs_in_duckdb_time" + IDEAL])
    needed = 100 * float(large["chance_needed_to_match_exact_search"])
    return [
        "in under 0.3 milliseconds",
        f"the best possible for {best_plans} of the {every} queries we checked, "
        f"and {100 * (max(ratios) - 1):.0f}% worse for the other",
        f"best left-deep order for {best_scores} of the {every} queries",
        f"We checked {every} queries",
        f"on {tried} small queries",
        f"QAOA ran on {tried}, with up to {most_joined} tables",
        *(f"{WORDS[len(QUERIES['Q2'].tables)]}{words}" for words in ("-table query", " tables")),
        "at about half the cost",
        "it switches to a rough shortcut from 12 tables",
        f"{orders['4']} for four tables, but {orders['6']} for six",
        f"of {tables_checked[0]} to {tables_checked[-1]} tables, and gave the {tried} smallest",
        f"For query Q10, {measured['runs_best_order']} of {int(measured['runs']):,} runs gave the "
        f"best order, where {percent(measured[BEST])} was expected",
        f"only {percent(guess('Q10', 'random yes/no choices')[BEST])} of the time with four",
        f"and {percent(guess('Q2', 'random yes/no choices')[BEST])} with five",
        f"assumed {int(large['angle_search_runs']):,} runs",
        f"{large['runs_in_exact_search_time']} runs fit in the time of the exact search",
        f"need a {needed:.0f}% chance of success",
        f"At 18 tables, DuckDB leaves time for {WORDS[int(large['runs_in_duckdb_time' + IDEAL])]} "
        "run at most, even in the ideal case",
        f"managed {percent(qaoa('Q10', 1)[BEST])} at four tables and "
        f"{percent(qaoa('Q2', 1)[BEST])} at five",
        f"uses {machine['logical_qubits']} qubits, but needs "
        f"{int(machine['physical_qubits']):,} real ones",
        f"costs {float(five['log_choice_cost']) / float(five['best_left_deep_cost']):.1f} times",
        f"{qubits['5']} for five tables and {qubits['6']} for six",
        f"that is {qaoa('Q2')['samples_for_99_percent']} runs of QAOA, or "
        f"{guess('Q2')['samples_for_99_percent']} random valid orders",
    ]


def test_every_number_in_the_readme_comes_from_the_results() -> None:
    text = plain(README.read_text(encoding="utf-8"))
    checked = [*chance_table(), *time_table(), *prose(), *COMPARISON]
    missing = [phrase for phrase in (*checked, *NOT_OUR_RESULTS) if phrase not in text]
    assert not missing
    assert unknown_numbers(text, [*checked, *NOT_OUR_RESULTS]) == []
    print(f"{len(checked)} statements in the README match the results files")


def test_the_comparison_with_random_picks_holds() -> None:
    text = plain(README.read_text(encoding="utf-8"))
    assert all(words in text for words in COMPARISON)

    def ratio(query: str) -> float:
        return float(qaoa(query)[BEST]) / float(guess(query)[BEST])

    assert {len(query.tables) for query in QUERIES.values()} == {3, 4, 5}
    for name, query in QUERIES.items():
        low, high = {3: (1.2, 3.0), 4: (0.8, 1.2), 5: (0.4, 0.6)}[len(query.tables)]
        assert low < ratio(name) < high, name
        if len(query.tables) >= 4:
            # "Mostly learned how to give a valid order": among valid answers, close to chance.
            share = "best_order_share_of_valid"
            assert 0.9 < float(qaoa(name)[share]) / float(guess(name)[share]) < 1.2
            assert float(qaoa(name)["chance_of_valid_order"]) > 10 * float(
                guess(name, "random yes/no choices")["chance_of_valid_order"]
            )
        if len(query.tables) == 4:  # angles tuned using the right answer
            assert float(qaoa(name, 5, BEST_ORDER)[BEST]) > 1.3 * float(guess(name)[BEST])
    lowest = "chance_of_lowest_score"  # judged by the order the simpler score prefers
    assert float(qaoa("Q2")[lowest]) < float(guess("Q2")[lowest])


def test_ordinary_planning_is_never_beaten() -> None:
    for row in read(OUTCOMES):  # QAOA can only give left-deep orders
        assert int(row["duckdb_plan_cost"]) <= int(row["best_left_deep_cost"])
    five = pick(committed("join-order-plans.csv"), query="Q2")
    assert five["duckdb_plan_is_left_deep"] == "False"
    assert 0.45 < float(five["duckdb_cost"]) / float(five["best_left_deep_cost"]) < 0.55
    rows = read(BREAK_EVEN)
    assert {int(row["tables"]) for row in rows} == set(range(4, 19, 2))
    for row in rows:  # every kind of hardware, even in the ideal case
        angles = 1000 * float(row["angle_search_seconds" + IDEAL])
        assert angles > max(float(row["duckdb_ms"]), float(row["exact_search_ms"]))
        assert angles > float(row["ms_per_run"])


def test_the_top_level_readme_gives_the_same_short_answer() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    (row,) = [
        line for line in text.splitlines() if "(experiments/query-optimiser/README.md)" in line
    ]
    row = plain(row)
    assert "Not in our tests." in row
    assert "better with three tables, about the same with four and about half as good" in row
    assert not re.search(r"\d", row)


@pytest.mark.parametrize("page", [README, NOTE, QUBO_NOTE], ids=["experiment", "QAOA", "QUBO"])
def test_links_inside_the_repository_work(page: Path) -> None:
    for target in re.findall(r"\]\((?!https?:)([^)]*)\)", page.read_text(encoding="utf-8")):
        name, _, section = target.partition("#")
        path = page.parent / name if name else page
        assert path.exists(), target
        if section:
            headings = re.findall(
                r"^#+ (.*)$", path.read_text(encoding="utf-8"), flags=re.MULTILINE
            )
            slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}
            assert section in slugs, target
