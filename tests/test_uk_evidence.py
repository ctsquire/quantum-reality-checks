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
        (COSTS, "gidney-2025-rsa2048", "physical_error_rate", "1", "not a percentage"),
        (COSTS, "roetteler-2017-p256", "physical_qubits", "9", "must be blank"),
        (COSTS, "roetteler-2017-p256", "cycle_time_us", "1", "must be blank"),
        (COSTS, "roetteler-2017-p256", "estimate_level", "physical", "is missing"),
        (EXPERTS, "gri-2025-10y-optimistic", "interpretation", "middle", "interpretation is"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "", "is missing"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "101", "above 100"),
        (EXPERTS, "gri-2025-10y-optimistic", "probability_percent", "0.49", "not a fraction"),
        (EXPERTS, "gri-2025-10y-optimistic", "target_year", "2036", "must equal"),
        (RETENTION, "paye", "category", "misc", "category is"),
        (RETENTION, "paye", "minimum_years", "36 months", "without a unit"),
        (RETENTION, "paye", "minimum_years", "", "blank for indefinite"),
        (RETENTION, "police-dna", "minimum_years", "50", "blank for indefinite"),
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


def test_required_attack_estimates_hold_the_published_values() -> None:
    costs = {cost.id: cost for cost in evidence.load_attack_costs(DATA / COSTS)}
    baseline = costs["gidney-ekera-2019-rsa2048"]
    assert (baseline.physical_qubits, baseline.gate_type) == (20_000_000, "Toffoli+T/2")
    n, log2_n = 2048, 11
    assert baseline.logical_qubits == round(3 * n + 0.002 * n * log2_n)

    newer = costs["gidney-2025-rsa2048"]
    assert (newer.logical_qubits, newer.gate_count) == (1399, 6_500_000_000)
    assert newer.physical_qubits == 897_864

    assert costs["roetteler-2017-p256"].logical_qubits == 2330
    assert costs["litinski-2023-ecc256-grid-1us"].gate_count == 109_000_000
    # This paper counts T gates. Reading them as Toffoli gates would overstate the cost.
    assert {
        cost.logical_qubits: cost.gate_type
        for cost in costs.values()
        if cost.id.startswith("haner-2020-")
    } == {2124: "T", 2619: "T", 2871: "T"}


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


def test_ncsc_milestones_are_present_and_statements_set_no_deadline() -> None:
    milestones = {item.id: item for item in evidence.load_milestones(DATA / MILESTONES)}
    for year in (2028, 2031, 2035):
        assert milestones[f"ncsc-{year}"].deadline_year == year
        assert milestones[f"ncsc-{year}"].deadline_date is None
    assert milestones["ncsc-urgent-2026"].deadline_date == date(2031, 1, 1)
    statements = [item for item in milestones.values() if item.instrument.endswith("statement")]
    assert len(statements) == 2
    assert not any(item.sets_deadline for item in statements)
