"""Check the front page against the results files and the four experiment READMEs."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from break_even import BEST_CASE, BLOCKS
from kpi_sampling import BEST, CHEAP, DEAR, MEASURED, SAMPLES, TYPICAL, WINNERS, WORK
from test_kpi_readme import plain, unknown_numbers
from test_kpi_sampling import Row, big, committed, duration, pick
from test_optimiser_readme import WORDS
from test_uk_exposure import as_range
from where_search import ROOT

from reality_checks.data_warehouse.minimum import STEPS_PER_ROOT

FRONT = ROOT / "README.md"
GLOSSARY = ROOT / "GLOSSARY.md"
EXPERIMENTS = {
    name: ROOT / "experiments" / name
    for name in ("data-warehouse", "kpi-sampling", "uk-quantum-safe", "query-optimiser")
}
PAGES = [FRONT, GLOSSARY, *(folder / "README.md" for folder in EXPERIMENTS.values())]

#: Numbers in the front page's own sections that are settings, not results.
NOT_OUR_RESULTS = (
    "estimate a rate of 12% to within 1 percentage point",
    "#20",
    "#32",
    "#38",
    "#39",
    "#46",
)
#: Checked by ``test_the_opening_answer_holds``.
OPENING = (
    "for the three data jobs we tested",
    "only on tables of thousands of trillions of rows, or if reading a table cost it nothing",
)


def results(experiment: str, name: str) -> list[Row]:
    return committed(EXPERIMENTS[experiment] / "results" / f"{name}.csv")


def top() -> str:
    """The front page down to "How this is built"."""
    return FRONT.read_text(encoding="utf-8").split("## How this is built")[0]


def table() -> dict[str, tuple[str, str, str]]:
    """The question, answer and link for each experiment."""
    rows = {}
    for line in top().splitlines():
        if line.startswith("|") and "experiments/" in line:
            question, answer, link = (cell.strip() for cell in line.strip("|").split(" | "))
            (name,) = [name for name in EXPERIMENTS if f"(experiments/{name}/README.md)" in link]
            rows[name] = (question, answer, link)
    return rows


def find_one_row(loading: str) -> Row:
    return pick(
        results("data-warehouse", "break-even"), query=BEST_CASE, loading=loading, profile=TYPICAL
    )


def claims() -> list[str]:
    """Every phrase below the answers table that quotes a result."""
    kpi = pick(
        committed(WINNERS),
        target_precision=0.01,
        loading="select-swap",
        profile=TYPICAL,
        sampling=CHEAP,
    )
    steps = int(pick(committed(WORK), target_precision=0.01)["mean_filter_runs"])
    assert pick(committed(SAMPLES), target_precision=0.01)["true_rate"] == "0.12"
    real, free, first = (find_one_row(loading) for loading in (BLOCKS, "free", "select-swap"))
    plans = [
        float(row["median_ms"])
        for row in results("query-optimiser", "join-order-timings")
        if row["step"] == "DuckDB chooses the join order"
    ]
    assert 0.2 < max(plans) < 0.3
    largest = max(int(row["rows"]) for row in results("data-warehouse", "classical-timings"))
    simulated = [
        *results("data-warehouse", "where-search"),
        *results("data-warehouse", "minimum-search"),
        *results("data-warehouse", "count-comparison"),
        *results("kpi-sampling", "quantum-small-tables"),
    ]
    joined = max(int(row["tables"]) for row in results("query-optimiser", "qaoa-results"))
    seconds = "quantum_seconds_at_2^40"
    return [
        f"quantum needs {steps:,} steps and a random sample needs "
        f"{int(kpi['usual_sample_rows']):,} rows",
        f"would take {duration(free[seconds])}, not {duration(real[seconds])}",
        f"for each of {WORDS[len(plans)]} queries in under 0.3 milliseconds",
        f"queries that combine up to {WORDS[joined]} tables",
        f"tables of up to {big(largest)} rows",
        f"tables of up to {max(int(row['rows']) for row in simulated)} rows",
        f"first estimated {duration(first[seconds])} to find one row, "
        f"not {duration(real[seconds])}",
        # Dürr & Høyer's proven limit, charged at first, against the charge used now.
        f"about {WORDS[round(22.5 / STEPS_PER_ROOT)]} times too many steps",
    ]


def test_every_number_below_the_answers_comes_from_the_results() -> None:
    text = plain("\n".join(line for line in top().splitlines() if not line.startswith("|")))
    text = text[text.index("Does a quantum computer") :]  # leave out the title and badges
    checked = claims()
    known = [*checked, *NOT_OUR_RESULTS[:1], *OPENING]
    assert [phrase for phrase in known if phrase not in text] == []
    assert unknown_numbers(text, [*known, *NOT_OUR_RESULTS]) == []
    print(f"{len(checked)} statements below the answers match the results files")


def test_the_opening_answer_holds() -> None:
    """Quantum won only on thousands of trillions of rows, or with free reads."""
    text = plain(top())
    assert all(words in text for words in OPENING)
    assert len(EXPERIMENTS) - 1 == 3  # every experiment but the UK one
    wins = [
        float(row[column])
        for rows in (results("data-warehouse", "break-even"), committed(WINNERS))
        for row in rows
        if row["loading"] in (BLOCKS, "select-swap", "row by row")
        for column in row
        if column.endswith(("wins_from_rows", "break_even_rows", "break_even_rows_slow_runner"))
        and row[column]
    ]
    assert len(wins) > 5
    assert min(wins) > 2000e12
    # Free reads do let quantum win, for both of those jobs.
    assert find_one_row("free")["break_even_rows"]
    assert any(row["wins_from_rows"] for row in committed(WINNERS) if row["loading"] == "free")
    # The third job, planning a query, was never won.
    for row in results("query-optimiser", "qaoa-results"):
        assert int(row["duckdb_plan_cost"]) <= int(row["best_left_deep_cost"])


def warehouse_row() -> list[str]:
    real = find_one_row(BLOCKS)
    fast, slow = (
        duration(real[f"ordinary_seconds{machine}_at_2^40"]) for machine in ("", "_slow_runner")
    )
    counts = [
        row
        for row in results("data-warehouse", "break-even")
        if row["query"].startswith("COUNT") and row["loading"] == "select-swap"
    ]
    # "It might beat a full count of an enormous table, but" a sample is sooner.
    assert any(row["break_even_rows"] for row in counts if row["ordinary_method"] == "exact count")
    sampled = [row for row in counts if row["ordinary_method"] != "exact count"]
    assert sampled
    assert not any(row["break_even_rows_slow_runner"] for row in sampled)
    assert fast.split()[1] == slow.split()[1]
    return [
        f"an ordinary database would take {fast.split()[0]} to {slow} to find one row",
        f"would take about {duration(real['quantum_seconds_at_2^40'])}.",
    ]


def kpi_row() -> list[str]:
    def at(sampling: str, profile: str) -> Row:
        return pick(
            committed(WINNERS),
            target_precision=0.01,
            loading="select-swap",
            profile=profile,
            sampling=sampling,
        )

    # "Sooner, in practice, no" holds at every price of a sample, on the best hardware too.
    for sampling in (CHEAP, MEASURED, DEAR):
        for profile in (TYPICAL, BEST):
            assert float(at(sampling, profile)["times_slower_at_2^40"]) > 100
    cheap, slower = at(CHEAP, TYPICAL), at(MEASURED, TYPICAL)
    ordinary = "ordinary_seconds_at_2^40"
    return [
        f"would take about {duration(cheap[ordinary])} if bigger tables cost nothing extra, "
        f"or {duration(slower[ordinary])} if they slow it down",
        f"would take about {duration(cheap['quantum_seconds_at_2^40'])}.",
    ]


def uk_row() -> list[str]:
    today = {
        row["years_secret"]: as_range(row)
        for row in results("uk-quantum-safe", "chance-by-years-secret")
        if row["migration_years"] == "0"
    }
    return [
        f"{today['30'].replace('least', 'least an')} chance that a code-breaking quantum computer "
        f"arrives within 30 years of the start of 2027, and a {today['6']} chance within 6.",
    ]


def optimiser_row() -> list[str]:
    rows = results("query-optimiser", "qaoa-results")
    sizes: dict[str, set[str]] = {"better": set(), "same": set(), "half": set()}
    for query in {row["query"] for row in rows}:
        guess = pick(rows, query=query, method="random valid order")
        found = pick(
            rows,
            query=query,
            method="QAOA",
            score="log",
            depth=5,
            tuned_for="lowest average score",
        )
        ratio = float(found["chance_of_best_order"]) / float(guess["chance_of_best_order"])
        verdict = "better" if ratio > 1.2 else "same" if ratio > 0.8 else "half"
        assert ratio > 0.4
        assert verdict != "half" or ratio < 0.6
        sizes[verdict].add(WORDS[int(found["tables"])])
    ((better,), (same,), (half,)) = sizes.values()
    return [
        f"On {WORDS[len({row['query'] for row in rows})]} small queries",
        f"better with {better} tables, about the same with {same} and about half as good with "
        f"{half}.",
    ]


ROWS = {
    "data-warehouse": warehouse_row,
    "kpi-sampling": kpi_row,
    "uk-quantum-safe": uk_row,
    "query-optimiser": optimiser_row,
}


@pytest.mark.parametrize("name", EXPERIMENTS)
def test_each_answer_is_built_from_the_results(name: str) -> None:
    question, answer, _ = table()[name]
    text = plain(answer)
    checked = ROWS[name]()
    assert [phrase for phrase in checked if phrase not in text] == []
    assert unknown_numbers(text, checked) == []
    assert unknown_numbers(question, ["±1 percentage point"]) == []


@pytest.mark.parametrize("name", EXPERIMENTS)
def test_each_answer_agrees_with_its_experiment_readme(name: str) -> None:
    question, answer, _ = table()[name]
    readme = plain((EXPERIMENTS[name] / "README.md").read_text(encoding="utf-8"))
    assert question.endswith("?")
    assert "In progress" not in answer
    opening = {
        "data-warehouse": "Not at any",
        "kpi-sampling": "practice, no.",
        "uk-quantum-safe": "For records that must stay secret for decades, probably already",
        "query-optimiser": "Not in our tests.",
    }[name]
    assert opening.lower() in answer.replace("**", "").lower()
    assert opening.lower() in readme.lower()


@pytest.mark.parametrize("name", EXPERIMENTS)
def test_every_experiment_links_to_the_glossary(name: str) -> None:
    readme = (EXPERIMENTS[name] / "README.md").read_text(encoding="utf-8")
    assert "](../../GLOSSARY.md)" in readme


def test_the_page_says_what_is_finished_and_what_is_not() -> None:
    text = top()
    assert len(table()) == 4
    for leftover in ("<!--", "PLACEHOLDER", "Work in progress", "In progress"):
        assert leftover not in FRONT.read_text(encoding="utf-8")
    assert "([#20](https://github.com/ctsquire/quantum-reality-checks/issues/20))" in text
    assert "still to come" not in text


def test_each_glossary_term_is_explained_once() -> None:
    lines = GLOSSARY.read_text(encoding="utf-8").splitlines()
    terms = [
        term.strip("`").lower()
        for line in lines
        if line.startswith("- ")
        for term in re.findall(r"\*\*(.+?)\*\*", line.split(":")[0])
    ]
    assert len(terms) > 50
    assert len(set(terms)) == len(terms)


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_links_inside_the_repository_work(page: Path) -> None:
    for target in re.findall(r"\]\((?!https?:)([^)]*)\)", page.read_text(encoding="utf-8")):
        name, _, section = target.partition("#")
        path = page.parent / name if name else page
        assert path.exists(), target
        if section and path.suffix == ".md":
            headings = re.findall(
                r"^#+ (.*)$", path.read_text(encoding="utf-8"), flags=re.MULTILINE
            )
            slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}
            assert section in slugs, target
