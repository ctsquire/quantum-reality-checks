"""Load the UK quantum-safe evidence tables, refusing any row that breaks the rules.

The tables live in ``experiments/uk-quantum-safe/data``; its README explains every column.
Pass that folder's files to the ``load_*`` functions. A bad row raises :class:`EvidenceError`
with the file name and row number.

The checks catch missing sources, malformed values and numbers far outside a sensible range. They
cannot catch a wrong value that still looks reasonable, such as 5 years typed as 6, or a Toffoli
count labelled as T gates. ``tests/test_uk_evidence.py`` guards the numbers themselves by comparing
them with a second copy taken from the sources.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

TARGETS = frozenset({"RSA-2048", "ECC-256"})
CURVES = frozenset({"P-256", "secp256k1", "generic 256-bit"})
ESTIMATE_LEVELS = frozenset({"logical_only", "physical"})
LOGICAL_QUBIT_BASES = frozenset({"algorithm", "algorithm_derived"})
GATE_TYPES = frozenset({"Toffoli", "T", "Toffoli+T/2"})
GATE_COUNT_BASES = frozenset({"per_run", "per_block", "expected"})
RUNTIME_BASES = frozenset({"per_run", "expected", "average_many_keys", "not_stated"})
BOUNDS = frozenset({"estimate", "upper_bound"})
HARDWARE = frozenset(
    {
        "superconducting",
        "superconducting_cat",
        "nearest_neighbour_grid",
        "long_range_links",
        "neutral_atom",
        "trapped_ion",
    }
)
INTERPRETATIONS = frozenset({"pessimistic", "optimistic"})
RETENTION_CATEGORIES = frozenset(
    {"business_tax", "financial", "pensions", "employment", "health", "legal_property", "lifetime"}
)
MEASURES = frozenset({"retention", "confidentiality", "legal_claim_window", "permitted_retention"})
PERIOD_TYPES = frozenset({"fixed", "after_event", "after_death", "to_age", "indefinite"})
OPEN_ENDED_PERIOD_TYPES = frozenset({"after_death", "indefinite"})
AUTHORITIES = frozenset({"legislation", "official_guidance"})
INSTRUMENTS = frozenset(
    {"guidance", "government_statement", "industry_statement", "executive_order"}
)

# Sensible ranges, wide enough for any published estimate. A value outside is a typing mistake or a
# wrong unit, such as qubits in millions, an error rate in percent or a time in seconds.
_COST_RANGES = {
    "logical_qubits": (1_000, 100_000),
    "gate_count": (1_000_000, 10**13),
    "physical_qubits": (5_000, 10**9),
    "runtime_hours": (0.01, 10**7),
    # Above about 1%, the usual error-correcting codes stop working.
    "physical_error_rate": (0.00001, 0.01),
    "cycle_time_us": (0.1, 10_000),
    "reaction_time_us": (0.1, 100_000),
}
# Atoms and ions are moved around, so a round of error checking takes far longer than on a chip.
_CYCLE_TIME_RANGES_US = {
    "superconducting": (0.1, 10),
    "superconducting_cat": (0.1, 10),
    "neutral_atom": (100, 10_000),
    "trapped_ion": (100, 10_000),
}

# Columns that only make sense once physical qubits and time are included.
_PHYSICAL_REQUIRED = (
    "physical_qubits",
    "runtime_hours",
    "runtime_as_stated",
    "runtime_basis",
    "runtime_bound",
    "error_correcting_code",
    "hardware",
)
_PHYSICAL_OPTIONAL = ("physical_error_rate", "cycle_time_us", "reaction_time_us")

_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INTEGER = re.compile(r"[0-9]+")
_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?")


class EvidenceError(ValueError):
    """A row in an evidence table is missing something or holds a value that is not allowed."""


@dataclass(frozen=True)
class Source:
    """Where a row's values came from, and when that page or paper was opened."""

    title: str
    url: str
    location: str
    accessed: date


@dataclass(frozen=True)
class AttackCost:
    """One published estimate of what it takes to break RSA-2048 or a 256-bit elliptic curve."""

    id: str
    target: str
    curve: str | None
    variant: str
    year: int
    estimate_level: str
    logical_qubits: int | None
    logical_qubits_basis: str | None
    gate_count: int | None
    gate_type: str | None
    gate_count_as_stated: str | None
    gate_count_basis: str | None
    physical_qubits: int | None
    counts_bound: str
    runtime_hours: float | None
    runtime_as_stated: str | None
    runtime_basis: str | None
    runtime_bound: str | None
    physical_error_rate: float | None
    cycle_time_us: float | None
    reaction_time_us: float | None
    error_correcting_code: str | None
    hardware: str | None
    source: Source
    assumptions: str
    notes: str


@dataclass(frozen=True)
class ExpertTimeline:
    """Experts' average chance that a code-breaking quantum computer exists by a given year."""

    id: str
    horizon_years: int
    base_year: int
    target_year: int
    interpretation: str
    probability_percent: float
    experts: int
    event: str
    edition: str
    source: Source
    assumptions: str
    notes: str


@dataclass(frozen=True)
class Retention:
    """How long a type of UK record is kept, or kept secret, and what starts the clock."""

    id: str
    category: str
    data_type: str
    measures: str
    minimum_years: float | None
    alternative_years_after_death: float | None
    period_type: str
    open_ended: bool
    clock_starts: str
    jurisdiction: str
    authority: str
    source: Source
    assumptions: str
    notes: str | None


@dataclass(frozen=True)
class Milestone:
    """A published date or statement about moving to post-quantum cryptography."""

    id: str
    issuer: str
    jurisdiction: str
    instrument: str
    published: date
    sets_deadline: bool
    deadline_year: int | None
    deadline_date: date | None
    applies_to: str
    action: str
    source: Source
    assumptions: str
    notes: str


Record = TypeVar("Record", AttackCost, ExpertTimeline, Retention, Milestone)


def columns(record: type[Record]) -> list[str]:
    """Return the CSV header for a record type, in order."""
    header: list[str] = []
    for field in fields(record):
        if field.name == "source":
            header += ["source_title", "source_url", "source_location", "accessed"]
        else:
            header.append(field.name)
    return header


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _require_range(name: str, value: float | None, limits: tuple[float, float]) -> None:
    low, high = limits
    _require(
        value is None or low <= value <= high,
        f"{name} is {value}, outside the sensible range {low} to {high}",
    )


class _Row:
    """Reads typed values from one CSV row. A blank optional value becomes ``None``."""

    def __init__(self, values: Mapping[str, str]) -> None:
        self._values = values

    def optional(self, column: str) -> str | None:
        value = self._values[column]
        _require(value == value.strip(), f"{column} has spaces around it: {value!r}")
        return value or None

    def text(self, column: str) -> str:
        value = self.optional(column)
        if value is None:
            raise EvidenceError(f"{column} is missing")
        return value

    def choice(self, column: str, allowed: frozenset[str]) -> str:
        value = self.text(column)
        _require(value in allowed, f"{column} is {value!r}, expected one of {sorted(allowed)}")
        return value

    def optional_choice(self, column: str, allowed: frozenset[str]) -> str | None:
        return None if self.optional(column) is None else self.choice(column, allowed)

    def integer(self, column: str) -> int:
        value = self.text(column)
        _require(
            _INTEGER.fullmatch(value) is not None and int(value) > 0,
            f"{column} must be a whole number above zero, got {value!r}",
        )
        return int(value)

    def optional_integer(self, column: str) -> int | None:
        return None if self.optional(column) is None else self.integer(column)

    def number(self, column: str) -> float:
        value = self.text(column)
        _require(
            _DECIMAL.fullmatch(value) is not None,
            f"{column} must be a plain number without a unit, got {value!r}",
        )
        return float(value)

    def optional_number(self, column: str) -> float | None:
        """Read a quantity such as a time or an error rate, where zero is never right."""
        if self.optional(column) is None:
            return None
        value = self.number(column)
        _require(value > 0, f"{column} must be above zero")
        return value

    def flag(self, column: str) -> bool:
        return self.choice(column, frozenset({"true", "false"})) == "true"

    def day(self, column: str) -> date:
        value = self.text(column)
        try:
            # The pattern matters: newer Pythons also accept forms such as 20261222.
            if _DATE.fullmatch(value):
                return date.fromisoformat(value)
        except ValueError:
            pass
        raise EvidenceError(f"{column} must be a real YYYY-MM-DD date, got {value!r}")

    def past_day(self, column: str) -> date:
        value = self.day(column)
        _require(value <= date.today(), f"{column} is in the future: {value}")
        return value

    def identifier(self) -> str:
        value = self.text("id")
        _require(
            _ID.fullmatch(value) is not None,
            f"id must be lower-case words joined by hyphens, got {value!r}",
        )
        return value

    def source(self) -> Source:
        url = self.text("source_url")
        try:
            parts = urlsplit(url)
        except ValueError:
            raise EvidenceError(f"source_url is not a valid link: {url!r}") from None
        _require(
            parts.scheme == "https" and "." in (parts.hostname or "") and not re.search(r"\s", url),
            f"source_url must be a full https link, got {url!r}",
        )
        return Source(
            title=self.text("source_title"),
            url=url,
            location=self.text("source_location"),
            accessed=self.past_day("accessed"),
        )


def _attack_cost(row: _Row) -> AttackCost:
    cost = AttackCost(
        id=row.identifier(),
        target=row.choice("target", TARGETS),
        curve=row.optional_choice("curve", CURVES),
        variant=row.text("variant"),
        year=row.integer("year"),
        estimate_level=row.choice("estimate_level", ESTIMATE_LEVELS),
        logical_qubits=row.optional_integer("logical_qubits"),
        logical_qubits_basis=row.optional_choice("logical_qubits_basis", LOGICAL_QUBIT_BASES),
        gate_count=row.optional_integer("gate_count"),
        gate_type=row.optional_choice("gate_type", GATE_TYPES),
        gate_count_as_stated=row.optional("gate_count_as_stated"),
        gate_count_basis=row.optional_choice("gate_count_basis", GATE_COUNT_BASES),
        physical_qubits=row.optional_integer("physical_qubits"),
        counts_bound=row.choice("counts_bound", BOUNDS),
        runtime_hours=row.optional_number("runtime_hours"),
        runtime_as_stated=row.optional("runtime_as_stated"),
        runtime_basis=row.optional_choice("runtime_basis", RUNTIME_BASES),
        runtime_bound=row.optional_choice("runtime_bound", BOUNDS),
        physical_error_rate=row.optional_number("physical_error_rate"),
        cycle_time_us=row.optional_number("cycle_time_us"),
        reaction_time_us=row.optional_number("reaction_time_us"),
        error_correcting_code=row.optional("error_correcting_code"),
        hardware=row.optional_choice("hardware", HARDWARE),
        source=row.source(),
        assumptions=row.text("assumptions"),
        notes=row.text("notes"),
    )
    _require(
        (cost.target == "ECC-256") == (cost.curve is not None),
        "curve must be given for ECC-256 and blank for RSA-2048",
    )
    # Shor published the attack in 1994, so an earlier year is a typing mistake.
    _require(1994 <= cost.year <= date.today().year, f"year is not plausible: {cost.year}")
    _require(
        (cost.logical_qubits is None) == (cost.logical_qubits_basis is None),
        "logical_qubits and logical_qubits_basis must be given together",
    )
    gates = (cost.gate_count, cost.gate_type, cost.gate_count_as_stated, cost.gate_count_basis)
    _require(
        len({value is None for value in gates}) == 1,
        "gate_count, gate_type, gate_count_as_stated and gate_count_basis must be given together",
    )
    if cost.estimate_level == "physical":
        for name in _PHYSICAL_REQUIRED:
            _require(getattr(cost, name) is not None, f"{name} is missing from a physical estimate")
    else:
        _require(
            cost.logical_qubits is not None and cost.gate_count is not None,
            "a logical_only estimate needs logical_qubits and gate_count",
        )
        for name in _PHYSICAL_REQUIRED + _PHYSICAL_OPTIONAL:
            _require(getattr(cost, name) is None, f"{name} must be blank in a logical_only row")
    for name, limits in _COST_RANGES.items():
        _require_range(name, getattr(cost, name), limits)
    if cost.hardware in _CYCLE_TIME_RANGES_US:
        _require_range(
            f"cycle_time_us for {cost.hardware}",
            cost.cycle_time_us,
            _CYCLE_TIME_RANGES_US[cost.hardware],
        )
    if cost.physical_qubits is not None and cost.logical_qubits is not None:
        _require(
            cost.physical_qubits > cost.logical_qubits,
            "physical_qubits must be more than logical_qubits",
        )
    return cost


def _expert_timeline(row: _Row) -> ExpertTimeline:
    timeline = ExpertTimeline(
        id=row.identifier(),
        horizon_years=row.integer("horizon_years"),
        base_year=row.integer("base_year"),
        target_year=row.integer("target_year"),
        interpretation=row.choice("interpretation", INTERPRETATIONS),
        probability_percent=row.number("probability_percent"),
        experts=row.integer("experts"),
        event=row.text("event"),
        edition=row.text("edition"),
        source=row.source(),
        assumptions=row.text("assumptions"),
        notes=row.text("notes"),
    )
    _require_range("horizon_years", timeline.horizon_years, (1, 50))
    _require_range("base_year", timeline.base_year, (2015, date.today().year))
    percent = timeline.probability_percent
    _require(percent <= 100, f"probability_percent is above 100: {percent}")
    _require(
        percent == 0 or percent >= 1,
        f"probability_percent must be a percentage, not a fraction: {percent}",
    )
    _require(
        timeline.target_year == timeline.base_year + timeline.horizon_years,
        "target_year must equal base_year plus horizon_years",
    )
    return timeline


def _retention(row: _Row) -> Retention:
    blank_years = row.optional("minimum_years") is None
    retention = Retention(
        id=row.identifier(),
        category=row.choice("category", RETENTION_CATEGORIES),
        data_type=row.text("data_type"),
        measures=row.choice("measures", MEASURES),
        minimum_years=None if blank_years else row.number("minimum_years"),
        alternative_years_after_death=row.optional_number("alternative_years_after_death"),
        period_type=row.choice("period_type", PERIOD_TYPES),
        open_ended=row.flag("open_ended"),
        clock_starts=row.text("clock_starts"),
        jurisdiction=row.text("jurisdiction"),
        authority=row.choice("authority", AUTHORITIES),
        source=row.source(),
        assumptions=row.text("assumptions"),
        notes=row.optional("notes"),
    )
    _require(
        retention.open_ended == (retention.period_type in OPEN_ENDED_PERIOD_TYPES),
        f"open_ended does not match period_type {retention.period_type!r}",
    )
    _require(
        blank_years == (retention.period_type == "indefinite"),
        "minimum_years must be blank for indefinite periods and given for all others",
    )
    _require_range("minimum_years", retention.minimum_years, (0, 150))
    alternative = retention.alternative_years_after_death
    _require(
        alternative is None
        or (
            not retention.open_ended
            and retention.minimum_years is not None
            and alternative < retention.minimum_years
        ),
        "alternative_years_after_death must be shorter than minimum_years, and blank if open-ended",
    )
    return retention


def _milestone(row: _Row) -> Milestone:
    exact_day = row.optional("deadline_date") is not None
    milestone = Milestone(
        id=row.identifier(),
        issuer=row.text("issuer"),
        jurisdiction=row.text("jurisdiction"),
        instrument=row.choice("instrument", INSTRUMENTS),
        published=row.past_day("published"),
        sets_deadline=row.flag("sets_deadline"),
        deadline_year=row.optional_integer("deadline_year"),
        deadline_date=row.day("deadline_date") if exact_day else None,
        applies_to=row.text("applies_to"),
        action=row.text("action"),
        source=row.source(),
        assumptions=row.text("assumptions"),
        notes=row.text("notes"),
    )
    _require(
        milestone.sets_deadline == (milestone.deadline_year is not None),
        "deadline_year must be given exactly when sets_deadline is true",
    )
    _require(
        milestone.deadline_date is None or milestone.deadline_date.year == milestone.deadline_year,
        "deadline_date must fall in deadline_year",
    )
    _require(
        milestone.deadline_year is None or milestone.deadline_year >= milestone.published.year,
        "deadline_year is before the publication date",
    )
    _require_range("deadline_year", milestone.deadline_year, (2015, 2100))
    return milestone


def _load(path: Path, record: type[Record], parse: Callable[[_Row], Record]) -> tuple[Record, ...]:
    expected = columns(record)
    records: list[Record] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file, strict=True)
        header = next(reader, None)
        if header != expected:
            raise EvidenceError(f"{path.name}: columns are {header}, expected {expected}")
        for number, values in enumerate(reader, start=1):
            try:
                _require(
                    len(values) == len(expected),
                    f"has {len(values)} values, expected {len(expected)}",
                )
                item = parse(_Row(dict(zip(expected, values, strict=True))))
                _require(item.id not in seen, f"id is repeated: {item.id}")
            except EvidenceError as error:
                raise EvidenceError(f"{path.name}, row {number}: {error}") from error
            seen.add(item.id)
            records.append(item)
    if not records:
        raise EvidenceError(f"{path.name}: has no rows")
    return tuple(records)


def load_attack_costs(path: Path) -> tuple[AttackCost, ...]:
    """Load ``attack_costs.csv``."""
    return _load(path, AttackCost, _attack_cost)


def load_expert_timelines(path: Path) -> tuple[ExpertTimeline, ...]:
    """Load ``expert_timelines.csv``."""
    return _load(path, ExpertTimeline, _expert_timeline)


def load_retention(path: Path) -> tuple[Retention, ...]:
    """Load ``uk_retention.csv``."""
    return _load(path, Retention, _retention)


def load_milestones(path: Path) -> tuple[Milestone, ...]:
    """Load ``uk_milestones.csv``."""
    return _load(path, Milestone, _milestone)
