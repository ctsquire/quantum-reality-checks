"""Check every number in the data-warehouse README against the committed results files."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from reality_checks.data_warehouse.break_even import known_match_steps, time_at
from reality_checks.shared.resource_estimates import PROFILES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from break_even import BEST_CASE, BLOCKS, CURVE_SIZES, QUTE_SECONDS
from test_break_even import (
    BEST,
    TYPICAL,
    Row,
    best_read,
    big,
    committed,
    compared,
    crossing,
    duration,
    figure,
    met_by_minimum,
    one,
    span,
    times_the_steps_to_be_surer,
)
from where_search import ROOT

FOLDER = ROOT / "experiments/data-warehouse"
README = FOLDER / "README.md"
REAL_READS = (BLOCKS, "select-swap", "row by row")
SAMPLE = "quickest of sample and count"

#: Numbers in the README that are definitions, published formulas or facts from other papers.
NOT_OUR_RESULTS = (
    "In 1996",
    "one row in a million",
    "4-core",
    "100 million rows",
    "a mix of 0 and 1",
    "about 1,000 rows to more than",
    "1 error in 10,000 operations",
    "means 2^40, about 1.1 trillion",
    "with 1 error in 10,000. To win",
    "1 match, number",
    "within 1%, against",
    "within 1% of the table's rows",
    "8 hours",
    "1,000 times rarer",
    "up to 1% of the time",
    "at most 1% of the time",
    "about 95% of the time",
    "run on up to 32",
    "(2023)",
    "(2021)",
    "(2024)",
    "(2026)",
    "2.14 times faster",
    "(π/4) × √(N/M)",
    "4.5 × √(N/M)",
    "2.7 × √N",
    "22.5 × √N + 1.4 × (log₂ N)²",
    "go wrong 1 time in 10,000",
    "right 99% of the time",
    "100 times bigger needs about 10 times as many steps, not 100",
    "10 times more precise takes about 10 times as many steps, or about 100 times as many rows",
    "1 row in 10 matches",
    "±1% took",
    "±0.1% took",
    "4 × (N − 2)",
    "N^0.5",
    "N^0.75",
    "N^1.5",
    "Python 3.10 to 3.13",
)


def results(name: str) -> list[Row]:
    return committed(FOLDER / "results" / f"{name}.csv")


def plain(text: str) -> str:
    """The words a reader sees on one line, without code blocks, link targets or list numbers."""
    text = re.sub(r"```.*?```|\]\([^)]*\)", " ", text, flags=re.DOTALL)
    text = re.sub(r"^\d+\. ", "", text, flags=re.MULTILINE)
    return " ".join(text.replace("**", "").split())


def ordinary(row: Row) -> str:
    fast, slow = (float(row[f"ordinary_seconds{end}_at_2^40"]) for end in ("", "_slow_runner"))
    return span(duration(fast), duration(slow))


def quantum(row: Row) -> str:
    return duration(float(row["quantum_seconds_at_2^40"]))


def results_table(table: list[Row]) -> list[str]:
    """The README's main table, for one kind of hardware."""
    against = {"scan": "", "exact count": ", against an exact count", SAMPLE: ", against a sample"}
    lines = []
    for query, method in dict.fromkeys((r["query"], r["ordinary_method"]) for r in table):
        if query in ("WHERE, no match", "COUNT within 0.1%"):
            continue
        at = {"query": query, "ordinary_method": method, "profile": TYPICAL}
        real, free = (one(table, **at, loading=read) for read in (best_read(query), "free"))
        cells = [query + against[method], ordinary(real)]
        cells += [text for row in (real, free) for text in (quantum(row), crossing(row))]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def headline(table: list[Row]) -> list[str]:
    """The short answer, which the README and the top-level README both give."""
    row = one(table, query=BEST_CASE, loading=BLOCKS, profile=TYPICAL)
    return [f"{ordinary(row)}", f"would take about {quantum(row)}"]


def split_ten_ways(read: str) -> str:
    """How much quicker the best case is when ten quantum computers share a trillion rows."""
    at = {"query": BEST_CASE, "loading": read, "profile": TYPICAL}
    estimates = results("break-even-estimates")
    times = [float(one(estimates, **at, rows=n)["quantum_seconds"]) for n in CURVE_SIZES]
    return figure(times[-1] / time_at(CURVE_SIZES[-1] / 10, CURVE_SIZES, times))


def comparison_claims(table: list[Row]) -> list[str]:
    """Statements that quote the break-even files."""
    best = one(table, query=BEST_CASE, loading=BLOCKS, profile=BEST)
    free = one(table, query=BEST_CASE, loading="free", profile=TYPICAL)
    level, rarer = (
        one(
            results("break-even-sensitivity"),
            loading=BLOCKS,
            profile=TYPICAL,
            deadline="working day",
            times_more_reliable=factor,
        )
        for factor in (1, 1000)
    )
    typical_far, best_far = (
        one(
            results("break-even-extrapolated"),
            query=BEST_CASE,
            profile=profile,
            duckdb_machine="fast",
        )
        for profile in (TYPICAL, BEST)
    )
    size = one(
        results("break-even-estimates"),
        query=BEST_CASE,
        loading=BLOCKS,
        profile=TYPICAL,
        rows=2**40,
    )
    counts = [
        one(
            table,
            query="COUNT within 1%",
            ordinary_method="exact count",
            loading="select-swap",
            profile=profile.name,
        )
        for profile in PROFILES
    ]
    crossed, crossed_slow = (
        [float(row[f"break_even_rows{end}"]) for row in counts if row[f"break_even_rows{end}"]]
        for end in ("", "_slow_runner")
    )
    won_free = sum(
        one(table, query=BEST_CASE, loading="free", profile=profile.name)["break_even_rows"] != ""
        for profile in PROFILES
    )

    never = sum(
        not one(
            results("break-even-extrapolated"),
            query=BEST_CASE,
            profile=profile.name,
            duckdb_machine="fast",
        )["extrapolated_break_even_rows"]
        for profile in PROFILES
    )

    far = results("break-even-extrapolated")
    met, met_slow = met_by_minimum(far, "fast"), met_by_minimum(far, "slow")

    def far_rows(row: Row) -> str:
        return f"{big(float(row['extrapolated_break_even_rows']) / 1e12)} trillion rows"

    return [
        f"or {quantum(best)} on the most favourable hardware",
        f"takes {quantum(best)} in the best case, or "
        f"{compared(best).removesuffix(' slower')} as long",
        f"Only {len(met)} of the {len(PROFILES)} models does so within that range, at about "
        f"{far_rows(met[0])}, where both take {duration(float(met[0]['seconds']))}",
        f"{len(met_slow)} of the {len(PROFILES)} do",
        f"`MIN` had not on {len(PROFILES) - len(met)} of them",
        f"about {times_the_steps_to_be_surer()} times as many steps",
        f"meets the ordinary database at about {far_rows(typical_far)}, a number with "
        f"{len(str(int(float(typical_far['extrapolated_break_even_rows']))))} digits. "
        f"Both would then take {duration(float(typical_far['seconds']))}",
        f"meets our faster DuckDB machine at about {far_rows(best_far)}, "
        f"after {duration(float(best_far['seconds']))}",
        f"from about {big(float(free['break_even_rows']))} rows, "
        f"where both take {duration(float(free['break_even_seconds']))}",
        f"from about {big(min(crossed))} rows. "
        f"That is like {figure(min(crossed) / 1e12)} tables of a trillion rows each",
        f"Only {len(PROFILES) - never} of our {len(PROFILES)} hardware models catch up",
        f"On {never} of the {len(PROFILES)} models `WHERE` had not caught up",
        f"on {len(crossed)} of the eight models, or on {len(crossed_slow)} against",
        f"win on only {won_free} of the eight models",
        f"about {big(float(size['physical_qubits']))} physical qubits",
        f"about {big(float(level['speed_up_to_stay_ahead']))} times faster",
        f"still need to be {big(float(rarer['speed_up_to_stay_ahead']))} times faster",
        f"about {split_ten_ways(BLOCKS)} times faster with real reads, or "
        f"{split_ten_ways('free')} times with free reads",
    ]


def other_claims() -> list[str]:
    """Statements that quote the DuckDB timings and the small-table results."""
    timings = results("classical-timings")
    scan, skipped = (
        float(one(timings, rows=10**8, distribution="uniform", query=query)["median_ms"])
        for query in ("first match", "first match, blocks skipped")
    )
    search = one(results("where-search"), rows=32, matching_rows=1)
    rough, fine = (
        one(
            results("count-estimates"),
            loading="costed",
            target_precision=precision,
            rows=4096,
            profile=TYPICAL,
        )
        for precision in (0.01, 0.001)
    )
    reads = [row for row in results("data-loading") if row["mode"] == "costed"]
    assert all(int(row["t_equivalent"]) == 4 * (int(row["rows"]) - 2) for row in reads)
    speed = one(results("classical-speeds"), distribution="uniform", query="first match")
    duckdb = float(speed["overhead_ms"]) / 1000 + 2**30 / float(speed["rows_per_second"])
    return [
        f"about {known_match_steps(10**6)} steps",
        f"took {skipped:.2f} milliseconds, against {scan:.0f} when it could not",
        f"With 32 rows and one match, the search needed {search['mean_total_checks']} checks",
        f"against {search['classical_expected_checks']} for checking rows one by one",
        f"in {search['correct']} of {search['runs']} runs",
        f"±1% took {int(rough['oracle_calls']):,} steps",
        f"±0.1% took {int(fine['oracle_calls']):,}",
        f"{int(rough['random_sample_rows_at_this_share']):,} and "
        f"{int(fine['random_sample_rows_at_this_share']):,} rows",
        f"or {int(one(reads, rows=4096)['t_equivalent']):,} for 4,096 rows",
        f"about {big(QUTE_SECONDS / duckdb)} times slower than our DuckDB speed",
    ]


def test_every_number_in_the_readme_comes_from_the_results() -> None:
    text = plain(README.read_text(encoding="utf-8"))
    table = results("break-even")
    checked = [
        *results_table(table),
        *headline(table),
        *comparison_claims(table),
        *other_claims(),
    ]
    missing = [phrase for phrase in (*checked, *NOT_OUR_RESULTS) if phrase not in text]
    assert not missing
    for phrase in sorted([*checked, *NOT_OUR_RESULTS], key=len, reverse=True):
        text = text.replace(phrase, " ")
    unchecked = [text[max(0, m.start() - 40) : m.end() + 20] for m in re.finditer(r"\d+", text)]
    assert not unchecked
    print(f"{len(checked)} statements in the README match the results files")


def test_the_answers_in_words_hold_on_every_kind_of_hardware() -> None:
    table = results("break-even")
    real = [row for row in table if row["loading"] in REAL_READS]
    searches = [row for row in real if "COUNT" not in row["query"]]
    sampled = [row for row in real if row["ordinary_method"] == SAMPLE]
    assert len({row["profile"] for row in searches}) == len(PROFILES) == 8
    for row in [*searches, *sampled]:
        assert not row["break_even_rows"]
        assert not row["break_even_rows_slow_runner"]
        assert float(row["times_slower_at_2^40"]) > 1
        assert int(row["largest_rows_checked"]) > 10**18  # "more than a million trillion"
    for row in results("break-even-sensitivity"):  # free reads: "already fast enough"
        if row["loading"] == "free" and row["profile"] == TYPICAL:
            assert float(row["speed_up_to_stay_ahead"]) <= 1


def test_the_top_level_readme_gives_the_same_short_answer() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    (row,) = [
        line for line in text.splitlines() if "(experiments/data-warehouse/README.md)" in line
    ]
    row = plain(row)
    claims = headline(results("break-even"))
    assert [phrase for phrase in claims if phrase not in row] == []
    for phrase in claims:
        row = row.replace(phrase, " ")
    assert not re.search(r"\d", row)


@pytest.mark.parametrize("page", [README, ROOT / "README.md"], ids=["experiment", "top level"])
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
