"""How likely is it that data outlasts its encryption, and by when should the encryption change?

The rule is Mosca's inequality. Data is exposed when

    years it must stay secret + years until migration finishes > years until the machine exists

where "the machine" is a quantum computer able to break today's public-key encryption. Nobody knows
that last number, so this module never picks one. It applies the rule to every year the experts were
asked about, and returns the range of chances those answers support.

Nothing is interpolated: the survey asked about 2030 and 2035, so a date between them gets the low
reading for 2030 and the high reading for 2035. Nothing is extrapolated: past the survey's last
year, the chance is "at least" the last low reading, with no upper figure.

Every year here is the start of that year. The caller always supplies the starting year. This module
never reads today's date, so the same inputs always give the same answer.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from reality_checks.uk_quantum_safe.evidence import ExpertTimeline, Retention

#: Child records are made before this age.
ADULT_AGE = 18
#: Records kept to a later birthday if the patient was 17 when treatment ended. The NHS keeps
#: children's records to the 25th birthday, or the 26th in that case. So the shortest wait is 8
#: years: from just under 17 to 25, or from just under 18 to 26.
BIRTHDAY_IF_17 = {"nhs-children": 26.0}


def is_exposed(secret_years: float, migration_years: float, years_to_machine: float) -> bool:
    """Mosca's inequality. ``years_to_machine`` is zero or less if the machine already exists."""
    if not (secret_years >= 0 and migration_years >= 0):
        raise ValueError("secret_years and migration_years must be zero or more")
    return secret_years + migration_years > years_to_machine


@dataclass(frozen=True)
class SurveyPoint:
    """The experts' average chance that the machine exists by ``year``, read both ways."""

    year: int
    low_percent: float
    high_percent: float


@dataclass(frozen=True)
class Chance:
    """A range of chances. ``high_percent`` is ``None`` where the survey gives no upper figure."""

    low_percent: float
    high_percent: float | None

    def __str__(self) -> str:
        if self.high_percent is None:
            return f"at least {self.low_percent:g}%"
        return f"{self.low_percent:g}% to {self.high_percent:g}%"


def survey_points(timelines: Iterable[ExpertTimeline]) -> tuple[SurveyPoint, ...]:
    """Pair the low and high reading for each year the survey asked about, earliest first."""
    readings: dict[str, dict[int, float]] = {"pessimistic": {}, "optimistic": {}}
    base_years = set()
    for item in timelines:
        base_years.add(item.base_year)
        if item.target_year in readings[item.interpretation]:
            raise ValueError(f"{item.target_year} has two {item.interpretation} readings")
        readings[item.interpretation][item.target_year] = item.probability_percent
    low, high = readings["pessimistic"], readings["optimistic"]
    if len(base_years) != 1 or low.keys() != high.keys():
        raise ValueError("need one survey, with a low and a high reading for every year")
    points = tuple(SurveyPoint(year, low[year], high[year]) for year in sorted(low))
    for values in ([p.low_percent for p in points], [p.high_percent for p in points]):
        if values != sorted(values):
            raise ValueError("the chance of the machine existing cannot fall over time")
    if any(point.low_percent > point.high_percent for point in points):
        raise ValueError("a low reading is above the high reading for the same year")
    return points


def chance_exposed(
    points: Sequence[SurveyPoint], start_year: int, secret_years: float, migration_years: float
) -> Chance:
    """The chance that data sent up to the end of migration outlasts its encryption.

    With ``migration_years`` of zero this is the chance for data sent at the start of
    ``start_year``. ``secret_years`` may be ``math.inf`` for data that must never be read.
    """
    low = 0.0
    for point in points:
        if not is_exposed(secret_years, migration_years, point.year - start_year):
            return Chance(low, point.high_percent)
        low = point.low_percent
    return Chance(low, None)


@dataclass(frozen=True)
class SecretPeriod:
    """How long a record made now stays secret, if it must be secret for as long as it is kept.

    ``shortest_years`` is less than ``stated_years`` if the source lets the record go sooner in some
    cases. ``could_be_longer`` marks clocks that start at a future event, such as leaving a job.
    """

    shortest_years: float
    stated_years: float
    could_be_longer: bool


def why_left_out(record: Retention) -> str | None:
    """Why a record type cannot be given a secret period, or ``None`` if it can."""
    if record.measures == "legal_claim_window":
        return "The period is how long someone can bring a legal claim, not how long to keep data"
    if record.minimum_years is None:
        return "The source gives no number of years"
    return None


def secret_period(record: Retention) -> SecretPeriod:
    """Turn a retention row into years, keeping what the source leaves uncertain."""
    if (reason := why_left_out(record)) is not None or record.minimum_years is None:
        raise ValueError(f"{record.id}: {reason}")
    stated = shortest = record.minimum_years
    if record.period_type == "to_age":
        until_if_17 = BIRTHDAY_IF_17.get(record.id, stated)
        shortest = max(0.0, min(stated - (ADULT_AGE - 1), until_if_17 - ADULT_AGE))
    alternative = record.alternative_years_after_death
    if alternative is not None:
        # The person could die soon after the record is made.
        shortest = min(shortest, alternative)
    return SecretPeriod(
        shortest_years=shortest,
        stated_years=stated,
        could_be_longer=record.period_type in {"after_event", "after_death"}
        # The source does not say which period wins, so a late death could extend this one.
        or (record.period_type == "fixed" and alternative is not None),
    )


def chance_for_period(
    points: Sequence[SurveyPoint], start_year: int, period: SecretPeriod, migration_years: float
) -> Chance:
    """The range from the shortest secret period to the stated one."""
    shortest = chance_exposed(points, start_year, period.shortest_years, migration_years)
    stated = chance_exposed(points, start_year, period.stated_years, migration_years)
    return Chance(shortest.low_percent, stated.high_percent)


@dataclass(frozen=True)
class FinishBy:
    """When migration must finish. Either year may be in the past, meaning it has been missed."""

    cautious_year: float
    latest_year: float


def finish_by(points: Sequence[SurveyPoint], period: SecretPeriod) -> FinishBy:
    """The same inequality, solved for the year migration finishes.

    The cautious year protects the data unless the machine arrives before the survey's first year.
    The latest year protects it unless the machine arrives before the first year that even the low
    reading calls at least 50% likely. After that, exposure is more likely than not on either
    reading. Finishing in the latest year is not safe, only the last moment before that.
    """
    even_odds = next((point.year for point in points if point.low_percent >= 50), None)
    if even_odds is None:
        raise ValueError("the survey never reaches a 50% chance")
    return FinishBy(points[0].year - period.stated_years, even_odds - period.shortest_years)
