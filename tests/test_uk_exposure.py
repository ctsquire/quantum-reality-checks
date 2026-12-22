"""Check the exposure calculation, rebuild the results, and check the README against them."""

from __future__ import annotations

import csv
import math
import re
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from reality_checks.uk_quantum_safe.evidence import (
    load_attack_costs,
    load_expert_timelines,
    load_milestones,
    load_retention,
)
from reality_checks.uk_quantum_safe.exposure import (
    Chance,
    SecretPeriod,
    chance_exposed,
    chance_for_period,
    finish_by,
    is_exposed,
    secret_period,
    survey_points,
    why_left_out,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from uk_data_exposure import (
    BY_DATA_TYPE,
    BY_YEARS,
    CHART,
    CHART_NAMES,
    DATA,
    EXPERIMENT,
    FINISH_BY,
    LEFT_OUT,
    MIGRATION_YEARS,
    RESULTS,
    START_YEAR,
    main,
)

TIMELINES = load_expert_timelines(DATA / "expert_timelines.csv")
POINTS = survey_points(TIMELINES)
RECORDS = {record.id: record for record in load_retention(DATA / "uk_retention.csv")}
MILESTONES = {item.id: item for item in load_milestones(DATA / "uk_milestones.csv")}
README = (EXPERIMENT / "README.md").read_text(encoding="utf-8")


def committed(name: str) -> list[dict[str, str]]:
    with (RESULTS / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def chance(secret: float, migration: float = 0, start: int = START_YEAR) -> Chance:
    return chance_exposed(POINTS, start, secret, migration)


@pytest.mark.parametrize(
    ("secret", "migration", "machine", "exposed"),
    [
        (6, 8, 13, True),
        (6, 8, 14, False),  # The rule is "more than", so an exact tie is not exposed.
        (6, 8, 15, False),
        (0, 0, 1, False),  # Zero retention and no wait: nothing to protect.
        (0, 5, 4, True),  # Zero retention, but the machine arrives during migration.
        (1, 0, 0, True),  # The machine already exists.
        (0, 0, -1, True),  # It has existed for a year.
        (math.inf, 0, 1000, True),  # Must be secret for ever.
    ],
)
def test_moscas_inequality(secret: float, migration: float, machine: float, exposed: bool) -> None:
    assert is_exposed(secret, migration, machine) is exposed


@pytest.mark.parametrize(("secret", "migration"), [(-1, 0), (0, -1), (math.nan, 0), (0, math.nan)])
def test_years_must_be_zero_or_more(secret: float, migration: float) -> None:
    with pytest.raises(ValueError, match="zero or more"):
        is_exposed(secret, migration, 10)


def test_survey_points_match_a_second_copy() -> None:
    """Global Risk Institute, Quantum Threat Timeline Report 2025, page 71."""
    assert [(p.year, p.low_percent, p.high_percent) for p in POINTS] == [
        (2030, 5, 15),
        (2035, 28, 49),
        (2040, 51, 70),
        (2045, 69, 86),
        (2055, 81, 93),
    ]


@pytest.mark.parametrize(
    ("secret", "migration", "expected"),
    [
        (0, 0, Chance(0, 15)),  # Before the first survey year.
        (3, 0, Chance(0, 15)),  # The start of 2030: "by 2030" has not finished yet.
        (4, 0, Chance(5, 49)),  # Between 2030 and 2035: low from one, high from the other.
        (0, 4, Chance(5, 49)),  # Only the total matters.
        (6, 8, Chance(51, 86)),
        (28, 0, Chance(69, 93)),  # The last year with an upper figure.
        (29, 0, Chance(81, None)),  # Past the survey: "at least", never an invented figure.
        (100, 12, Chance(81, None)),
        (math.inf, 0, Chance(81, None)),  # Open-ended secrecy is still not called certain.
    ],
)
def test_chance_brackets_the_survey_without_guessing(
    secret: float, migration: float, expected: Chance
) -> None:
    assert chance(secret, migration) == expected


def test_timeline_already_passed() -> None:
    # Starting after every survey year, even data with no secrecy period is "at least 81%".
    assert chance(0, start=2060) == Chance(81, None)
    assert chance(0, start=2036) == Chance(28, 70)


def test_waiting_longer_never_lowers_the_chance() -> None:
    found = [chance(years / 2) for years in range(80)]
    lows = [item.low_percent for item in found]
    highs = [math.inf if item.high_percent is None else item.high_percent for item in found]
    assert lows == sorted(lows)
    assert highs == sorted(highs)
    assert all(low <= high for low, high in zip(lows, highs, strict=True))


def test_survey_problems_are_refused() -> None:
    first, *rest = TIMELINES
    with pytest.raises(ValueError, match="two pessimistic readings"):
        survey_points([first, *TIMELINES])
    with pytest.raises(ValueError, match="low and a high"):
        survey_points(rest)
    with pytest.raises(ValueError, match="one survey"):
        survey_points([replace(first, base_year=2024), *rest])
    with pytest.raises(ValueError, match="cannot fall"):
        survey_points([replace(first, probability_percent=99), *rest])
    with pytest.raises(ValueError, match="above the high"):
        survey_points([replace(first, probability_percent=20), *rest])
    with pytest.raises(ValueError, match="never reaches"):
        finish_by(POINTS[:2], SecretPeriod(1, 1, False))


@pytest.mark.parametrize(
    ("record", "shortest", "stated", "could_be_longer"),
    [
        ("company-accounting-tax", 6, 6, False),  # fixed
        ("right-to-work", 2, 2, True),  # after a future event
        ("nhs-gp-patient", 10, 10, True),  # life plus 10 years
        ("nhs-children", 8, 25, False),  # to age 25, or 26 if treatment ended at 17
        ("looked-after-children", 15, 75, False),  # to 75, or 15 years after an early death
        ("nhs-mental-health", 10, 20, True),  # 20 years, or 10 after death
        ("nhs-cancer", 8, 30, True),  # 30 from diagnosis, or 8 after death
    ],
)
def test_each_kind_of_period(
    record: str, shortest: float, stated: float, could_be_longer: bool
) -> None:
    assert secret_period(RECORDS[record]) == SecretPeriod(shortest, stated, could_be_longer)


def test_a_range_of_periods_gives_the_widest_range_of_chances() -> None:
    assert chance_for_period(POINTS, START_YEAR, SecretPeriod(10, 20, True), 0) == Chance(28, 93)
    assert chance_for_period(POINTS, START_YEAR, SecretPeriod(8, 30, True), 0) == Chance(5, None)


def test_rows_without_a_usable_number_are_left_out_not_guessed() -> None:
    left_out = {name for name, record in RECORDS.items() if why_left_out(record) is not None}
    assert left_out == {
        "pension-member-records",
        "land-register",
        "police-dna",
        "deed-claims",
        "land-claims",
    }
    assert left_out == {row["id"] for row in committed(LEFT_OUT)}
    assert RECORDS.keys() - left_out == CHART_NAMES.keys()
    for name in left_out:
        with pytest.raises(ValueError, match=name):
            secret_period(RECORDS[name])


def test_finish_year_is_the_inequality_solved_for_migration() -> None:
    """Finishing on time caps the chance. Finishing a year late breaks the cap."""
    start = 1900  # Early enough that every finish year is still ahead.
    for name in CHART_NAMES:
        period = secret_period(RECORDS[name])
        dates = finish_by(POINTS, period)
        cautious, latest = dates.cautious_year - start, dates.latest_year - start
        assert chance(period.stated_years, cautious, start) == Chance(0, 15)
        assert chance(period.stated_years, cautious + 1, start) == Chance(5, 49)
        assert chance(period.shortest_years, latest, start) == Chance(28, 70)
        assert chance(period.shortest_years, latest + 1, start) == Chance(51, 86)


def test_committed_results_can_be_rebuilt(tmp_path: Path) -> None:
    main(["--output", str(tmp_path)])
    for name in (BY_YEARS, BY_DATA_TYPE, FINISH_BY, LEFT_OUT):
        rebuilt = (tmp_path / name).read_bytes()
        assert rebuilt == (RESULTS / name).read_bytes().replace(b"\r\n", b"\n"), name
    # Fonts can shift a chart by a pixel between machines, so only check that both were drawn.
    for folder in (tmp_path, RESULTS):
        assert (folder / CHART).read_bytes().startswith(b"\x89PNG")


# The README. Its tables are rebuilt from the results. Every other number must appear in one of the
# phrases below, which take their numbers from the data and results wherever they are findings.


def as_range(row: dict[str, str], single_period: bool = True) -> str:
    low, high = row["chance_low_percent"], row["chance_high_percent"]
    if high:
        return f"{low}% to {high}%"
    return f"at least {low}%" if single_period else f"{low}% or more"


def table_rows(first_cell: str) -> list[str]:
    """The body of the README table whose header starts with ``first_cell``."""
    lines = README.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"| {first_cell} |"))
    end = next(i for i in range(start, len(lines)) if not lines[i].startswith("|"))
    return lines[start + 2 : end]


def test_readme_look_up_table() -> None:
    cells: dict[str, list[str]] = {}
    for row in committed(BY_YEARS):
        cells.setdefault(row["years_secret"], []).append(as_range(row))
    lines = table_rows("Must stay secret for")
    assert len(lines) == 7
    for line in lines:
        years = line.split()[1]
        assert line == f"| {years} years | " + " | ".join(cells[years]) + " |"


def test_readme_examples_table() -> None:
    dates = {row["data_type"]: row for row in committed(FINISH_BY)}
    chances: dict[str, list[dict[str, str]]] = {}
    for row in committed(BY_DATA_TYPE):
        chances.setdefault(row["data_type"], []).append(row)
    lines = table_rows("Kind of data")
    assert len(lines) == 7
    for line in lines:
        name = line.split("|")[1].strip()
        row = dates[name]
        years, shortest = row["stated_years"], row["shortest_years"]
        single = shortest == years
        if not single:
            years = f"{shortest} to {years}"
        if row["could_be_longer"] == "true":
            years += " or more"
        shown = [as_range(item, single) for item in chances[name][:3]]
        finish = f"{row['cautious_year']} to {row['latest_year']}"
        assert line == "| " + " | ".join([name, years, *shown, finish]) + " |"


def test_readme_milestones_table() -> None:
    lines = table_rows("By")
    years = [MILESTONES[f"ncsc-{year}"].deadline_year for year in (2028, 2031, 2035)]
    assert [line.split()[1] for line in lines] == [str(year) for year in years]
    assert MIGRATION_YEARS == (0, 4, 8, 12)
    for line, migration in zip(lines[1:], (4, 8), strict=True):
        finish = START_YEAR + migration
        assert line.startswith(f"| {finish} |")
        longest = max(
            years
            for years in range(50)
            if finish_by(POINTS, SecretPeriod(years, years, False)).latest_year >= finish
        )
        assert line.endswith(f"| {longest} years or less |")
        assert finish > POINTS[0].year  # So neither meets the cautious year.


def test_every_other_readme_number_is_accounted_for() -> None:
    today = {
        row["years_secret"]: row for row in committed(BY_YEARS) if row["migration_years"] == "0"
    }
    passed = [row["already_passed"] for row in committed(FINISH_BY)]
    assert [row["measures"] for row in committed(FINISH_BY)].count("confidentiality") == 1
    assert len(RECORDS) - len(passed) == 5
    not_both = [
        row["could_be_longer"] for row in committed(FINISH_BY) if row["already_passed"] != "both"
    ]

    # Appendix A.4 of the survey: how many experts chose each band for 15 years ahead, from "under
    # 1%" to "over 99%". The same counts rebuild the published averages in test_uk_evidence.py.
    answers = (0, 3, 5, 3, 9, 4, 2)
    assert sum(answers) == TIMELINES[0].experts == 26
    assert (answers[0] + answers[1], answers[-1]) == (3, 2)

    costs = {cost.id: cost for cost in load_attack_costs(DATA / "attack_costs.csv")}
    large, small = costs["gidney-ekera-2019-rsa2048"], costs["cain-2026-rsa2048-space"]
    assert large.runtime_hours is not None
    assert small.runtime_hours is not None
    assert small.physical_qubits is not None
    assert large.physical_qubits == 20_000_000
    assert small.runtime_hours > 100 * 24 * 365.25
    assert str(MILESTONES["ncsc-urgent-2026"].deadline_date) == "2031-01-01"

    children = secret_period(RECORDS["nhs-children"])
    first, even_odds = POINTS[0], next(p for p in POINTS if p.low_percent >= 50)
    phrases = [
        "a 2025 survey of 26 experts",
        "Take data sent at the start of 2027.",
        f"{as_range(today['30'])} if it must stay secret for 30 years",
        f"between {as_range(today['6']).replace('to', 'and')} for 6 years, a common period for tax",
        f"at most {today['3']['chance_high_percent']}% for 3 years",
        f"Bar chart of {len(passed)} kinds of UK data",
        "from the start of 2027, against the official target dates of 2028, 2031 and 2035 and the "
        f"experts' chances for {first.year} to {POINTS[-1].year}",
        "secret for 6 years, at an organisation that finishes migrating in 8. The last data sent "
        f"the old way stays sensitive until {6 + 8} years from now",
        f"{len(RECORDS)} published UK periods",
        f"We could use {len(passed)}.",
        'such as "about 50%"',
        "migrations that finish in 4, 8 or 12 years",
        "Finishing in 4 or 8 years would meet the 2031 and 2035 milestones",
        f"counts from 1 January {START_YEAR},",
        "The survey asked about 2030, 2035, 2040, 2045 and 2055. For 2033, we take the low figure "
        "for 2030 and the high figure for 2035. After 2055",
        f"before {first.year}, which the experts put at no more than {first.high_percent:g}%",
        f"gives a {even_odds.low_percent:g}% chance by {even_odds.year}. Finishing then is not "
        f"safe: the chance is still {chance(0, even_odds.year - START_YEAR)}",
        "happened at the start of 2027",
        f"Of the {len(passed)} kinds of data, at least {passed.count('both')} have already passed "
        f"both years. On our assumptions, {passed.count('cautious year')} more have passed only "
        f"the cautious one and {passed.count('neither')} have passed neither",
        f"Of these {len(not_both)} kinds, {not_both.count('true')} could need keeping for longer",
        "it happens at the start of 2027",
        f"whole life plus {RECORDS['nhs-gp-patient'].minimum_years:g} years",
        f"both fall after {first.year}",
        f"Of the {len(passed)}, only the census rule",
        "for 2040, three of the 26 said 5% or less and two said 99% or more",
        "one survey, from 2025",
        "kept until the 25th birthday, or the 26th if the patient was 17 when treatment ended. So "
        f"we show {children.stated_years:g} years for a newborn and {children.shortest_years:g} "
        "for someone about to turn 18",
        'such as "20 years, or 10 years after death"',
        f"Five of the {len(RECORDS)} rows are left out",
        "the 100-year line",
        "One RSA design needs 20 million quantum bits (qubits) and about "
        f"{large.runtime_hours:.0f} hours. Another needs about "
        f"{round(small.physical_qubits, -3):,} and more than 100 years",
        "Mosca (2018)",
        "said in December 2026",
        "by 1 January 2031",
        f"before {START_YEAR} + *X* + *Y*",
        "the lower end is 0%",
        f"uses {first.year}, the survey's first year. The later year uses {even_odds.year}, the "
        "first year whose low reading is at least 50%",
    ]
    prose = plain(README)
    for phrase in phrases:
        assert phrase in prose, phrase
        prose = prose.replace(phrase, " ")
    assert re.findall(r".{0,30}\d.{0,30}", prose) == []


def plain(markdown: str) -> str:
    """The text on one line, without tables, code, link addresses, list numbers or bold marks."""
    lines = [re.sub(r"^\d\. ", "", line) for line in markdown.splitlines()]
    text = "\n".join(line for line in lines if not line.startswith("|"))
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"\]\([^)]*\)", "", text).replace("[", "").replace("**", "")
    return " ".join(text.replace("\n> ", "\n").split())


def test_readme_explains_the_required_terms_and_limits() -> None:
    for term in (
        "Encryption",
        "public-key cryptography",
        "RSA",
        "elliptic curve",
        "post-quantum cryptography",
        "harvest now, decrypt later",
        "Mosca's inequality",
        "cryptographically relevant quantum computer",
    ):
        assert f"**{term}**" in README, term
    prose = plain(README)
    assert "It is not security or legal advice." in prose
    assert "they cannot be compared like for like, because each paper assumes" in prose
    assert "These sums do not use it. They still rest on expert opinion about dates" in prose
    assert "](notes/common-hardware.md)" in README


def test_top_level_readme_row_matches_the_results() -> None:
    top = (EXPERIMENT.parents[1] / "README.md").read_text(encoding="utf-8")
    row = next(line for line in top.splitlines() if line.startswith("| When does UK data need"))
    today = {
        item["years_secret"]: as_range(item)
        for item in committed(BY_YEARS)
        if item["migration_years"] == "0"
    }
    assert f"{today['30'].replace('least', 'least an')} chance" in row
    assert "within 30 years of the start of 2027" in row
    assert f"a {today['6']} chance within 6." in row
    assert re.findall(r"\d+", row) == ["81", "30", "2027", "5", "49", "6"]
    assert "](experiments/uk-quantum-safe/README.md)" in row
