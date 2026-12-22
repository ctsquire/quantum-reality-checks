"""Check the UK quantum-safe evidence tables, and that bad rows are refused. Uses no network."""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from reality_checks.uk_quantum_safe import evidence
from reality_checks.uk_quantum_safe.evidence import EvidenceError

DATA = Path(__file__).resolve().parents[1] / "experiments" / "uk-quantum-safe" / "data"
COSTS = "attack_costs.csv"
EXPERTS = "expert_timelines.csv"
RETENTION = "uk_retention.csv"
MILESTONES = "uk_milestones.csv"
LOADERS: dict[str, Callable[[Path], tuple[Any, ...]]] = {
    COSTS: evidence.load_attack_costs,
    EXPERTS: evidence.load_expert_timelines,
    RETENTION: evidence.load_retention,
    MILESTONES: evidence.load_milestones,
}
OFFICIAL_SITES = (
    "https://www.gov.uk/",
    "https://www.legislation.gov.uk/",
    "https://www.nationalarchives.gov.uk/",
    "https://www.thepensionsregulator.gov.uk/",
    "https://digital.nhs.uk/",
)


def read(name: str) -> list[dict[str, str]]:
    with (DATA / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.mark.parametrize("name", LOADERS)
def test_every_row_loads_with_a_source_and_access_date(name: str) -> None:
    records = LOADERS[name](DATA / name)
    assert len(records) == len(read(name))
    for record in records:
        assert record.source.title
        assert record.source.location
        assert record.source.url.startswith("https://")
        assert record.source.accessed >= date(2026, 12, 22)


@pytest.mark.parametrize("name", LOADERS)
def test_readme_explains_every_column(name: str) -> None:
    readme = (DATA / "README.md").read_text(encoding="utf-8")
    missing = [column for column in read(name)[0] if f"`{column}`" not in readme]
    assert not missing


@pytest.mark.parametrize("name", LOADERS)
@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("source_title", "", "source_title is missing"),
        ("source_title", " padded", "spaces around"),
        ("source_location", "", "source_location is missing"),
        ("assumptions", "", "assumptions is missing"),
        ("source_url", "", "source_url is missing"),
        ("source_url", "http://example.org/paper", "full https link"),
        ("source_url", "arxiv.org/abs/1905.09749", "full https link"),
        ("source_url", "https://example.org/a paper", "full https link"),
        ("source_url", "https://[broken", "not a valid link"),
        ("accessed", "", "accessed is missing"),
        ("accessed", "22/12/2026", "YYYY-MM-DD"),
        ("accessed", "20261222", "YYYY-MM-DD"),
        ("accessed", "2026-02-30", "YYYY-MM-DD"),
        ("accessed", (date.today() + timedelta(days=2)).isoformat(), "in the future"),
        ("id", "Not An Id", "id must be"),
    ],
)
def test_bad_source_details_are_refused(
    tmp_path: Path, name: str, column: str, value: str, message: str
) -> None:
    rows = read(name)
    rows[1][column] = value
    path = write(tmp_path / name, rows)
    with pytest.raises(EvidenceError, match=rf"^{re.escape(name)}, row 2: .*{message}"):
        LOADERS[name](path)


@pytest.mark.parametrize(
    ("name", "row_id", "column", "value", "message"),
    [
        (COSTS, "gidney-2025-rsa2048", "target", "RSA-1024", "target is"),
        (COSTS, "gidney-2025-rsa2048", "curve", "P-256", "curve must"),
        (COSTS, "roetteler-2017-p256", "curve", "", "curve must"),
        (COSTS, "gidney-2025-rsa2048", "year", "1905", "not plausible"),
        (COSTS, "gidney-2025-rsa2048", "gate_type", "CNOT", "gate_type is"),
        (COSTS, "gidney-2025-rsa2048", "gate_type", "", "given together"),
        (COSTS, "gidney-2025-rsa2048", "logical_qubits_basis", "", "given together"),
        (COSTS, "gidney-2025-rsa2048", "physical_qubits", "0.9M", "whole number"),
        (COSTS, "gidney-2025-rsa2048", "physical_qubits", "0", "whole number"),
        (COSTS, "gidney-2025-rsa2048", "physical_qubits", "", "is missing"),
        (COSTS, "gidney-2025-rsa2048", "runtime_hours", "5 days", "without a unit"),
        (COSTS, "gidney-2025-rsa2048", "runtime_hours", "nan", "without a unit"),
        (COSTS, "gidney-2025-rsa2048", "runtime_hours", "-1", "without a unit"),
        (COSTS, "gidney-2025-rsa2048", "runtime_hours", "0", "above zero"),
        (COSTS, "gidney-2025-rsa2048", "physical_error_rate", "0.1%", "without a unit"),
        (COSTS, "gidney-2025-rsa2048", "physical_error_rate", "0.1", "sensible range"),
        (COSTS, "gidney-2025-rsa2048", "logical_qubits", "1", "sensible range"),
        (COSTS, "gidney-2025-rsa2048", "physical_qubits", "1000000000000", "sensible range"),
        (COSTS, "babbush-2026-ecc256-fewgates", "gate_count", "70", "sensible range"),
        (COSTS, "babbush-2026-ecc256-fewgates", "runtime_hours", "0.0003", "sensible range"),
        (COSTS, "webster-2026-rsa2048-1ms-month", "cycle_time_us", "1", "trapped_ion"),
        (COSTS, "gidney-ekera-2019-rsa2048", "cycle_time_us", "1000", "superconducting"),
        (COSTS, "litinski-2023-ecc256-grid-1us", "logical_qubits", "0", "whole number"),
        (COSTS, "cain-2026-ecc256-space", "logical_qubits", "9740", "more than logical"),
        (COSTS, "roetteler-2017-p256", "physical_qubits", "9", "must be blank"),
        (COSTS, "roetteler-2017-p256", "cycle_time_us", "1", "must be blank"),
        (COSTS, "roetteler-2017-p256", "estimate_level", "physical", "is missing"),
        (EXPERTS, "gri-2025-10y-optimistic", "interpretation", "middle", "interpretation is"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "", "is missing"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "101", "above 100"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "0.49", "not a fraction"),
        (EXPERTS, "gri-2025-10y-optimistic", "target_year", "2036", "must equal"),
        (EXPERTS, "gri-2025-10y-optimistic", "horizon_years", "2035", "sensible range"),
        (RETENTION, "paye", "category", "misc", "category is"),
        (RETENTION, "paye", "minimum_years", "36 months", "without a unit"),
        (RETENTION, "paye", "minimum_years", "", "blank for indefinite"),
        (RETENTION, "police-dna", "minimum_years", "50", "blank for indefinite"),
        (RETENTION, "paye", "minimum_years", "2020", "sensible range"),
        (RETENTION, "nhs-cancer", "alternative_years_after_death", "30", "must be shorter"),
        (RETENTION, "nhs-gp-patient", "alternative_years_after_death", "5", "blank if open-ended"),
        (RETENTION, "paye", "open_ended", "yes", "open_ended is"),
        (RETENTION, "paye", "open_ended", "true", "does not match"),
        (RETENTION, "paye", "clock_starts", "", "is missing"),
        (MILESTONES, "ncsc-2028", "instrument", "law", "instrument is"),
        (MILESTONES, "ncsc-2028", "published", "2025-13-01", "YYYY-MM-DD"),
        (MILESTONES, "ncsc-2028", "deadline_year", "", "exactly when"),
        (MILESTONES, "ncsc-2028", "deadline_year", "2020", "before the publication"),
        (MILESTONES, "ncsc-2028", "deadline_date", "2029-01-01", "must fall in"),
        (MILESTONES, "industry-joint-statement-2026", "deadline_year", "2031", "exactly when"),
    ],
)
def test_bad_values_are_refused(
    tmp_path: Path, name: str, row_id: str, column: str, value: str, message: str
) -> None:
    rows = read(name)
    next(row for row in rows if row["id"] == row_id)[column] = value
    path = write(tmp_path / name, rows)
    with pytest.raises(EvidenceError, match=message):
        LOADERS[name](path)


@pytest.mark.parametrize("name", LOADERS)
def test_bad_files_are_refused(tmp_path: Path, name: str) -> None:
    rows = read(name)
    repeated = write(tmp_path / "repeated.csv", [*rows, rows[0]])
    with pytest.raises(EvidenceError, match="id is repeated"):
        LOADERS[name](repeated)

    no_link = write(
        tmp_path / "no_link.csv",
        [{key: value for key, value in row.items() if key != "source_url"} for row in rows],
    )
    with pytest.raises(EvidenceError, match="columns are"):
        LOADERS[name](no_link)

    header = ",".join(rows[0])
    for text, message in [
        ("", "columns are"),
        (f"{header}\n", "has no rows"),
        (f"{header}\nonly-one-value\n", "has 1 values"),
    ]:
        path = tmp_path / "broken.csv"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(EvidenceError, match=message):
            LOADERS[name](path)


# A second copy of the numbers, typed from the sources and not from the CSV files. If one of these
# tests fails, open the source at the place named and find out which copy is wrong.
# Columns: logical qubits, gates, gate type, gate basis, physical qubits, hours, runtime basis,
# error rate, cycle time in microseconds, reaction time in microseconds.
PUBLISHED_COSTS: dict[str, tuple[object, ...]] = {
    # arXiv 1905.09749v3: abstract (3n + 0.002 n lg n), tables 1 and 2 on page 3
    "gidney-ekera-2019-rsa2048": (
        *(6189, 2.7e9, "Toffoli+T/2", "per_run"),
        *(20e6, 0.31 * 24, "expected", 1e-3, 1, 10),
    ),
    # arXiv 2505.15917v1: table 5 on page 18, section 3.2 on page 20
    "gidney-2025-rsa2048": (
        *(1399, 6.5e9, "Toffoli", "expected"),
        *(897_864, 4.96 * 24, "expected", 1e-3, 1, 10),
    ),
    # arXiv 2302.06639v2: tables IV and V on page 37
    "gouzien-2023-rsa2048": (
        *(6214, None, None, None),
        *(349_133, 4 * 24, "expected", None, 0.5, None),
    ),
    "gouzien-2023-ecc256": (
        *(2326, None, None, None),
        *(126_133, 9, "expected", None, 0.5, None),
    ),
    # arXiv 2505.15907v1: abstract; reaction time on page 11
    "zhou-2025-rsa2048": (
        *(None, None, None, None),
        *(19e6, 5.6 * 24, "not_stated", 1e-3, 1000, 1000),
    ),
    # arXiv 2602.11457v2: table VI on page 18
    "webster-2026-rsa2048-1us-month": (
        *(None, None, None, None),
        *(94e3, 30 * 24, "expected", 1e-3, 1, 10),
    ),
    "webster-2026-rsa2048-1us-day": (
        *(None, None, None, None),
        *(381e3, 24, "expected", 1e-3, 1, 10),
    ),
    "webster-2026-rsa2048-1ms-month": (
        *(None, None, None, None),
        *(2.7e6, 30 * 24, "expected", 1e-4, 1000, 10_000),
    ),
    # arXiv 2603.28627v1: figure 3 on page 6; error rates also on page 5
    "cain-2026-rsa2048-space": (
        *(1399, 6.5e9, "Toffoli", "expected"),
        *(11_033, 4.3e4 * 24, "not_stated", 0.065 / 100, 1000, None),
    ),
    "cain-2026-rsa2048-balanced": (
        *(1399, 6.5e9, "Toffoli", "expected"),
        *(13_255, 1.0e4 * 24, "not_stated", 0.065 / 100, 1000, None),
    ),
    "cain-2026-rsa2048-time": (
        *(6144, 5.3e9, "Toffoli", "per_run"),
        *(102_000, 97 * 24, "not_stated", None, 1000, None),
    ),
    "cain-2026-ecc256-space": (
        *(1200, 9.0e7, "Toffoli", "per_run"),
        *(9739, 1.0e3 * 24, "not_stated", 0.070 / 100, 1000, None),
    ),
    "cain-2026-ecc256-balanced": (
        *(1200, 9.0e7, "Toffoli", "per_run"),
        *(11_961, 264 * 24, "not_stated", 0.070 / 100, 1000, None),
    ),
    "cain-2026-ecc256-time": (
        *(1450, 7.0e7, "Toffoli", "per_run"),
        *(26_000, 10 * 24, "not_stated", None, 1000, None),
    ),
    # arXiv 1706.06752v3: table 2 on page 21
    "roetteler-2017-p256": (2330, 1.26e11, "Toffoli", "per_run", *[None] * 6),
    # arXiv 2001.09580v1: table 1 on page 12. This paper counts T gates.
    "haner-2020-p256-lowwidth": (2124, 1.72 * 2**32, "T", "per_run", *[None] * 6),
    "haner-2020-p256-lowt": (2619, 1.08 * 2**31, "T", "per_run", *[None] * 6),
    "haner-2020-p256-lowdepth": (2871, 1.34 * 2**32, "T", "per_run", *[None] * 6),
    # arXiv 2306.08585v1: figure 1 on page 2, two blocks per key on pages 9 and 10, section 2
    "litinski-2023-ecc256-single-key": (3000, 2 * 109e6, "Toffoli", "per_run", *[None] * 6),
    "litinski-2023-ecc256-grid-1us": (
        *(3000, 109e6, "Toffoli", "per_block"),
        *(9.4e6, 3.8, "average_many_keys", None, 1, None),
    ),
    "litinski-2023-ecc256-grid-1ms": (
        *(3000, 109e6, "Toffoli", "per_block"),
        *(9.4e6, 160 * 24, "average_many_keys", None, 1000, None),
    ),
    "litinski-2023-ecc256-av-1ms": (
        *(3000, 109e6, "Toffoli", "per_block"),
        *(6.9e6, 16, "average_many_keys", None, 1000, None),
    ),
    # arXiv 2510.23212v1: table II on page 2
    "gu-2025-p256": (4352, 1.33e9, "Toffoli", "per_run", *[None] * 6),
    # arXiv 2603.28846v2: abstract on page 1, runtimes on page 8
    "babbush-2026-ecc256-fewqubits": (
        *(1200, 90e6, "Toffoli", "per_run"),
        *(500e3, 23 / 60, "per_run", 1e-3, 1, 10),
    ),
    "babbush-2026-ecc256-fewgates": (
        *(1450, 70e6, "Toffoli", "per_run"),
        *(500e3, 18 / 60, "per_run", 1e-3, 1, 10),
    ),
    # arXiv 2606.02235v1: table 2 on page 4
    "schrottenloher-2026-secp256k1-1208": (1208, 2**26.11, "Toffoli", "per_run", *[None] * 6),
    "schrottenloher-2026-secp256k1-1462": (1462, 2**25.78, "Toffoli", "per_run", *[None] * 6),
    "schrottenloher-2026-anyprime-1208": (1208, 2**26.66, "Toffoli", "per_run", *[None] * 6),
    "schrottenloher-2026-anyprime-1462": (1462, 2**26.33, "Toffoli", "per_run", *[None] * 6),
    # arXiv 2609.05625v1: abstract on page 1, error rate on page 5, table I on page 8
    "haner-2026-ecc256": (
        *(1450, 40e6, "Toffoli", "per_run"),
        *(19_397, 616.555, "per_run", 1e-4, None, None),
    ),
}


def test_attack_costs_match_the_second_copy() -> None:
    costs = {cost.id: cost for cost in evidence.load_attack_costs(DATA / COSTS)}
    assert costs.keys() == PUBLISHED_COSTS.keys()
    for key, published in PUBLISHED_COSTS.items():
        cost = costs[key]
        stored = (
            *(cost.logical_qubits, cost.gate_count, cost.gate_type, cost.gate_count_basis),
            *(cost.physical_qubits, cost.runtime_hours, cost.runtime_basis),
            *(cost.physical_error_rate, cost.cycle_time_us, cost.reaction_time_us),
        )
        for actual, expected in zip(stored, published, strict=True):
            if isinstance(expected, int | float):
                assert actual == pytest.approx(expected, rel=1e-3), key
            else:
                assert actual == expected, key


# Minimum years, then the other period that applies after a death (if the source gives one).
# The place to look in each source is the row's source_location; the wording is quoted briefly.
PUBLISHED_RETENTION: dict[str, tuple[int | None, int | None]] = {
    "company-accounting-tax": (6, None),  # GOV.UK company records: 6 years
    "self-employed-tax": (5, None),  # GOV.UK self-employed records: at least 5 years
    "paye": (3, None),  # GOV.UK PAYE records: 3 years
    "vat": (6, None),  # GOV.UK VAT records: at least 6 years
    "companies-act-private": (3, None),  # section 388(4)(a)
    "companies-act-public": (6, None),  # section 388(4)(b)
    "money-laundering-checks": (5, None),  # regulation 40(3)
    "pension-scheme-books": (6, None),  # regulation 14
    "pension-member-records": (None, None),  # regulator's code: as long as relevant
    "auto-enrolment": (6, None),  # regulation 8(1)
    "auto-enrolment-opt-out": (4, None),  # regulation 8(2)
    "right-to-work": (2, None),  # GOV.UK: 2 years after they stop working for you
    "asbestos-health": (40, None),  # regulation 22(1)(b)
    "hazardous-substances-health": (40, None),  # regulation 11(3)
    "radiation-health": (30, None),  # regulation 25(2)(c)
    "nhs-adult-health": (8, None),  # NHS care records table, for all the nhs- rows
    "nhs-adult-social-care": (8, None),
    "nhs-children": (25, None),
    "nhs-dental": (11, None),
    "nhs-maternity": (25, None),
    "nhs-mental-health": (20, 10),
    "nhs-long-term-illness": (20, 10),
    "nhs-cancer": (30, 8),
    "nhs-cjd": (30, 10),
    "nhs-sexual-assault-centre": (30, 10),
    "nhs-gp-patient": (10, None),
    "nhs-gp-deregistered": (100, None),
    "blood-traceability": (30, None),  # regulation 9(1)(e)
    "clinical-trials": (25, None),  # regulation 31A(7)
    "land-register": (None, None),  # HM Land Registry: typically kept indefinitely
    "deed-claims": (12, None),  # section 8(1)
    "land-claims": (12, None),  # section 15(1)
    "adoption": (100, None),  # regulation 6
    "looked-after-children": (75, 15),  # regulation 50(1)(a) and (b)
    "census": (100, None),  # National Archives guide, section 4.3
    "police-dna": (None, None),  # section 63I(2): may be retained indefinitely
}


def test_retention_periods_match_the_second_copy() -> None:
    stored = {
        item.id: (item.minimum_years, item.alternative_years_after_death)
        for item in evidence.load_retention(DATA / RETENTION)
    }
    assert stored == PUBLISHED_RETENTION


def test_converted_numbers_match_the_wording_of_the_source() -> None:
    hours = {"minutes": 1 / 60, "hours": 1, "day": 24, "days": 24, "month": 30 * 24}
    powers_of_two = 0
    for cost in evidence.load_attack_costs(DATA / COSTS):
        stated = re.fullmatch(r"(?:([\d.]+) \* )?2\^([\d.]+)", cost.gate_count_as_stated or "")
        if stated:
            powers_of_two += 1
            assert cost.gate_count == round(float(stated[1] or 1) * 2 ** float(stated[2]))
        if cost.runtime_as_stated:
            amount, unit = cost.runtime_as_stated.split()
            assert cost.runtime_hours == pytest.approx(float(amount) * hours[unit], rel=1e-3)
    assert powers_of_two == 7


def test_expert_averages_follow_from_the_raw_answers() -> None:
    """Rebuild the published averages from the answer counts in the report's Appendix A.4."""
    answers = {
        5: (13, 5, 6, 1, 1, 0, 0),
        10: (3, 4, 6, 7, 4, 1, 1),
        15: (0, 3, 5, 3, 9, 4, 2),
        20: (0, 0, 2, 6, 6, 4, 8),
        30: (0, 0, 1, 3, 5, 5, 12),
    }
    band_values = {
        "pessimistic": (0, 1, 5, 30, 70, 95, 99),
        "optimistic": (1, 5, 30, 70, 95, 99, 100),
    }
    timelines = evidence.load_expert_timelines(DATA / EXPERTS)
    assert {(item.horizon_years, item.interpretation) for item in timelines} == {
        (horizon, reading) for horizon in answers for reading in band_values
    }
    for item in timelines:
        counts = answers[item.horizon_years]
        assert sum(counts) == item.experts
        values = band_values[item.interpretation]
        average = sum(n * p for n, p in zip(counts, values, strict=True)) / item.experts
        assert item.probability_percent == pytest.approx(average, abs=0.5), item.id


def test_retention_covers_every_category_from_official_sources() -> None:
    records = evidence.load_retention(DATA / RETENTION)
    assert {record.category for record in records} == evidence.RETENTION_CATEGORIES
    assert {record.period_type for record in records} == evidence.PERIOD_TYPES
    for record in records:
        assert record.source.url.startswith(OFFICIAL_SITES), record.id
        is_law = record.source.url.startswith("https://www.legislation.gov.uk/")
        assert (record.authority == "legislation") == is_law, record.id


def test_milestones_match_the_second_copy() -> None:
    milestones = evidence.load_milestones(DATA / MILESTONES)
    assert {item.id: (item.deadline_year, item.deadline_date) for item in milestones} == {
        # NCSC timelines, executive summary: "by 2028", "by 2031", "by 2035"
        "ncsc-2028": (2028, None),
        "ncsc-2031": (2031, None),
        "ncsc-2035": (2035, None),
        # NCSC news, 2 December 2026: "by 1st January 2031"
        "ncsc-urgent-2026": (2031, date(2031, 1, 1)),
        # Neither joint statement gives a date
        "us-joint-statement-2026": (None, None),
        "industry-joint-statement-2026": (None, None),
        # Executive Order 14412, section 4(b)
        "us-eo-14412-keys": (2030, date(2030, 12, 31)),
        "us-eo-14412-signatures": (2031, date(2031, 12, 31)),
    }
