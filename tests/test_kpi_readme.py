"""Check every number in the KPI sampling README against the committed results files."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import pytest

from reality_checks.kpi_sampling.sampling import RATE
from reality_checks.shared.resource_estimates import PROFILES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from kpi_sampling import (
    BEST,
    BLOCK_IDEA,
    CHEAP,
    DEAR,
    DESIGNS,
    MEASURED,
    PRECISIONS,
    SAMPLES,
    SIDE_BY_SIDE,
    SMALL,
    TIMES,
    TYPICAL,
    WINNERS,
    WORK,
)
from test_kpi_sampling import (
    SHOWN,
    Row,
    big,
    committed,
    duration,
    figure,
    pick,
    points,
    start,
)
from where_search import ROOT

README = ROOT / "experiments/kpi-sampling/README.md"
NOTE = ROOT / "experiments/kpi-sampling/notes/precision-against-reads.md"
WHO = ("", "slow_machine_", "guaranteed_sample_")

#: Numbers in the README that are settings, definitions, formulas or facts from other papers.
NOT_OUR_RESULTS = (
    "the true rate is 12%",
    "between 11% and 13%, 95 times in 100",
    "±1 here means 11% to 13%",
    "10 times more precise, a sample needs 100 times as many rows",
    "about 10 times as many steps",
    "simulated 1,000 samples at each of 10 levels",
    "where 950 is expected",
    "up to 100 million rows",
    "tables of 8 and 16 visits",
    "means 2^40, about 1.1 trillion",
    "A 95% confidence interval",
    "about 95% of the time",
    "1 error in 10,000 operations",
    "±1 point with real reads",
    "table is for ±1 point",
    "within ±0.5 points",
    "Run 100 shots at once, on 100 machines",
    "with a rate of 12% throughout",
    "4-core",
    "(2023)",
    "(2026)",
    "(2025)",
    "on up to 8 rows",
    "p × (1 − p) × (1.96 ÷ e)² rows",
    "√(p × (1 − p) ÷ rows)",
    "about 1 ÷ e",
    "Python 3.10 to 3.13",
    "three prices for a sample",
    "eight models",
    "about two standard errors either way",
    "quicker of two ways we costed",
    "so we tried three",
    "any of the three prices",
    "tables thousands of times bigger",
    "We estimated two ideas",
    "its two parts separately",
    "More on the last two",
)


#: Digits, and the numbers written as words. "One" is left out, as it is seldom a number.
NUMBERS = re.compile(
    r"\d+|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|hundreds|thousands)\b",
    re.IGNORECASE,
)


def unknown_numbers(text: str, known: list[str]) -> list[str]:
    """Where a number is left once every known phrase is taken out."""
    for phrase in sorted(known, key=len, reverse=True):
        text = text.replace(phrase, " ")
    return [text[max(0, m.start() - 40) : m.end() + 20] for m in NUMBERS.finditer(text)]


def plain(text: str) -> str:
    """The words a reader sees on one line, without code blocks, link targets or list numbers."""
    text = re.sub(r"```.*?```|\]\([^)]*\)", " ", text, flags=re.DOTALL)
    text = re.sub(r"^\d+\. ", "", text, flags=re.MULTILINE)
    return " ".join(text.replace("**", "").split())


def at(precision: float, loading: str, sampling: str, profile: str = TYPICAL) -> Row:
    return pick(
        committed(WINNERS),
        target_precision=precision,
        loading=loading,
        profile=profile,
        sampling=sampling,
    )


def quantum(row: Row) -> str:
    return duration(row["quantum_seconds_at_2^40"])


def ordinary(row: Row) -> str:
    return duration(row["ordinary_seconds_at_2^40"])


def results_table() -> list[str]:
    """A trillion rows, cheap sampling, on the main hardware model, under its headings."""
    lines = [
        "| Precision, points | Sample: rows | Sample: time | Quantum: steps "
        "| Quantum: real reads | Quantum: free reads |",
        "|---|---|---|---|---|---|",
    ]
    for precision in SHOWN:
        real, free = (at(precision, read, CHEAP) for read in ("select-swap", "free"))
        assert float(real["times_slower_at_2^40"]) > float(free["times_slower_at_2^40"]) > 1
        cells = [
            points(precision),
            f"{int(real['usual_sample_rows']):,}",
            ordinary(real),
            f"{int(pick(committed(WORK), target_precision=precision)['mean_filter_runs']):,}",
            quantum(real),
            quantum(free),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return [" ".join(lines)]


PRICES = {
    CHEAP: "Cheap | DuckDB picks whole blocks of rows, and a bigger table costs nothing extra",
    MEASURED: "As measured | The same, but the small slowdown on bigger tables carries on",
    DEAR: "Dear | DuckDB reads the whole table to pick rows one by one",
}


def price_table() -> list[str]:
    """What a sample costs, under its headings."""
    lines = [
        "| Sampling | What it assumes | Sample, a trillion rows | Quantum wins from, free reads |",
        "|---|---|---|---|",
    ]
    for sampling, words in PRICES.items():
        row = at(0.01, "free", sampling)
        wins = start(row)
        wins = wins if wins == "none" else f"{wins} rows"
        lines.append(f"| {words} | {ordinary(row)} | {wins} |")
    return [" ".join(lines)]


def headline() -> list[str]:
    """The short answer, which the README and the top-level README both give."""
    row = at(0.01, "select-swap", CHEAP)
    return [
        f"about {ordinary(row)}",
        "if bigger tables cost nothing extra",
        ordinary(at(0.01, "select-swap", MEASURED)),
        f"would take about {quantum(row)}",
    ]


def prose() -> list[str]:
    """Every other phrase that quotes a result."""
    real, free = (at(0.01, read, CHEAP) for read in ("select-swap", "free"))
    rows = int(real["usual_sample_rows"])
    steps = int(pick(committed(WORK), target_precision=0.01)["mean_filter_runs"])
    slowing = at(0.01, "free", MEASURED)
    drawn = [int(row["runs_within_target"]) for row in committed(SAMPLES)]
    small = committed(SMALL)
    every = [
        float(at(0.01, "select-swap", CHEAP, profile.name)["quantum_seconds_at_2^40"])
        for profile in PROFILES
    ]
    size = pick(
        committed(TIMES), target_precision=0.01, loading="select-swap", profile=TYPICAL, rows=2**40
    )
    dated, mixed = (
        pick(committed(DESIGNS), table=order, design="blocks of rows")
        for order in ("date order", "random order")
    )
    together = pick(
        committed(SIDE_BY_SIDE), target_precision=0.01, loading="free", profile=BEST, sampling=CHEAP
    )
    tie = pick(
        committed(SIDE_BY_SIDE), target_precision=0.05, loading="free", profile=BEST, sampling=CHEAP
    )
    assert 0.8 < float(tie["times_slower_at_2^40"]) < 1.25  # "a near-tie", whoever leads
    block = pick(committed(BLOCK_IDEA), target_precision=0.002, profile=BEST)
    assert float(block["quantum_seconds"]) < float(block["ordinary_seconds_dear"])
    assert "rough estimate" in block["quality"]
    return [
        f"needs {rows:,} random rows",
        f"{steps:,}, against {rows:,} rows for the sample",
        f"this one would take {ordinary(at(0.01, 'free', MEASURED))}. The slowest way we costed "
        f"would take {ordinary(at(0.01, 'free', DEAR))}. Both are far less than "
        f"{quantum(at(0.01, 'select-swap', DEAR))}",
        f"still take {quantum(free)}, or {big(free['times_slower_at_2^40'])} times as long",
        f"from about {big(slowing['wins_from_rows'])} rows, "
        f"where both take {duration(slowing['seconds_there'])}",
        f"The same {rows:,} rows",
        f"Between {min(drawn)} and {max(drawn)} of each 1,000 were close enough",
        f"{sum(int(r['runs_containing_truth']) for r in small)} of "
        f"{sum(int(r['runs']) for r in small)} runs",
        f"For {rows:,} rows it is about {100 * math.sqrt(RATE * (1 - RATE) / rows):.2f} points",
        f"from {duration(min(every))} to {duration(max(every))}",
        f"about {big(size['physical_qubits'])} qubits",
        f"only {dated['runs_within_target']} of {int(dated['runs']):,} were close enough",
        f"only {dated['runs_within_target']} of {int(dated['runs']):,} quick samples",
        f"Shuffled, {mixed['runs_within_target']} were",
        f"{points(tie['target_precision'])} points becomes a near-tie",
        f"At ±1 point the sample is still "
        f"{figure(float(together['times_slower_at_2^40']))} times quicker",
        f"{points(block['target_precision'])} points would take "
        f"{duration(block['quantum_seconds'])} on the best hardware",
    ]


def test_every_number_in_the_readme_comes_from_the_results() -> None:
    text = plain(README.read_text(encoding="utf-8"))
    checked = [*results_table(), *price_table(), *headline(), *prose()]
    missing = [phrase for phrase in (*checked, *NOT_OUR_RESULTS) if phrase not in text]
    assert not missing
    assert unknown_numbers(text, [*checked, *NOT_OUR_RESULTS]) == []
    print(f"{len(checked)} statements in the README match the results files")


def test_the_answers_in_words_hold_at_every_precision() -> None:
    table = committed(WINNERS)
    assert len(PROFILES) == 8  # "eight models"
    assert len({row["target_precision"] for row in table}) == len(PRECISIONS) == 10
    real = [row for row in table if row["loading"] != "free"]
    # "Wins nothing up to a trillion rows at any of the three prices."
    assert {row["sampling"] for row in real} == {CHEAP, MEASURED, DEAR}
    assert all(
        float(row[f"{who}wins_from_rows"] or math.inf) > 2**40 for row in real for who in WHO
    )
    # "Its few wins are on tables thousands of times bigger, against dear sampling."
    won = [row for row in real if any(row[f"{who}wins_from_rows"] for who in WHO)]
    assert {row["sampling"] for row in won} == {DEAR}
    assert 0 < len(won) < len(real) / 10
    earliest = min(float(row[f"{who}wins_from_rows"] or math.inf) for row in won for who in WHO)
    assert earliest > 2000 * 2**40
    # Quick sampling wins everywhere, even against free reads.
    assert not any(
        row[f"{who}wins_from_rows"] for row in table if row["sampling"] == CHEAP for who in WHO
    )
    # "With real reads, it stays far ahead", even with every shot in a batch at once.
    assert all(
        float(row["times_slower_at_2^40"]) > 1000
        for row in committed(SIDE_BY_SIDE)
        if row["loading"] != "free" and row["sampling"] == CHEAP
    )


def test_the_promise_about_finer_answers_holds() -> None:
    """10 times finer: about 10 times the steps, against 100 times the rows."""
    work = {float(row["target_precision"]): row for row in committed(WORK)}
    rough, fine = work[0.01], work[0.0001]
    steps = float(fine["mean_filter_runs"]) / float(rough["mean_filter_runs"])
    assert 8 < math.sqrt(steps) < 13
    rows = float(fine["usual_sample_rows"]) / float(rough["usual_sample_rows"])
    assert math.sqrt(rows) == pytest.approx(100, rel=0.01)


def test_the_top_level_readme_gives_the_same_short_answer() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    (row,) = [line for line in text.splitlines() if "(experiments/kpi-sampling/README.md)" in line]
    row = plain(row)
    claims = [*headline(), "within ±1 percentage point"]
    assert [phrase for phrase in claims if phrase not in row] == []
    for phrase in claims:
        row = row.replace(phrase, " ")
    assert not re.search(r"\d", row)


@pytest.mark.parametrize(
    "page", [README, NOTE, ROOT / "README.md"], ids=["experiment", "note", "top level"]
)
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
