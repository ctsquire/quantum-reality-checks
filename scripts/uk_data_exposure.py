"""Work out how likely UK data is to outlast its encryption, and by when it should be migrated.

Writes four CSV tables and a chart to ``experiments/uk-quantum-safe/results``. Needs only the
committed evidence tables.
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reality_checks.shared.charts import COLOURS
from reality_checks.uk_quantum_safe.evidence import (
    Milestone,
    Retention,
    load_expert_timelines,
    load_milestones,
    load_retention,
)
from reality_checks.uk_quantum_safe.exposure import (
    Chance,
    SecretPeriod,
    SurveyPoint,
    chance_exposed,
    chance_for_period,
    finish_by,
    secret_period,
    survey_points,
    why_left_out,
)

if TYPE_CHECKING:
    from matplotlib.figure import Figure

EXPERIMENT = Path(__file__).resolve().parents[1] / "experiments/uk-quantum-safe"
DATA, RESULTS = EXPERIMENT / "data", EXPERIMENT / "results"
BY_YEARS = "chance-by-years-secret.csv"
BY_DATA_TYPE = "chance-by-data-type.csv"
FINISH_BY = "finish-by.csv"
LEFT_OUT = "left-out.csv"
CHART = "uk-data-exposure.png"

#: The calculation counts from 1 January 2027, the first New Year after the evidence was gathered on
#: 22 December 2026. It is fixed so that the results never change with today's date.
START_YEAR = 2027
#: Assumed years until migration finishes. 0 is data sent on the first day, before any migration.
#: 4 and 8 finish at the NCSC's 2031 and 2035 milestones. 12 finishes four years late.
MIGRATION_YEARS = (0, 4, 8, 12)
YEARS_SECRET = (0, 1, 2, 3, 5, 6, 8, 10, 15, 20, 25, 30, 50, 75, 100)
#: The chart stops here. Longer bars run off the edge with an arrow.
CHART_END = 2064

#: Short names for the chart. Every row that is not left out must have one.
CHART_NAMES = {
    "company-accounting-tax": "Company tax",
    "self-employed-tax": "Self-employed tax",
    "paye": "Payroll (PAYE)",
    "vat": "VAT",
    "companies-act-private": "Private company accounts",
    "companies-act-public": "Public company accounts",
    "money-laundering-checks": "Money laundering checks",
    "pension-scheme-books": "Pension scheme books",
    "auto-enrolment": "Pension auto-enrolment",
    "auto-enrolment-opt-out": "Pension opt-out notices",
    "right-to-work": "Right to work documents",
    "asbestos-health": "Asbestos worker health",
    "hazardous-substances-health": "Hazardous substance worker health",
    "radiation-health": "Radiation worker health",
    "nhs-adult-health": "Adult health",
    "nhs-adult-social-care": "Adult social care",
    "nhs-children": "Children's health",
    "nhs-dental": "Dental",
    "nhs-maternity": "Maternity",
    "nhs-mental-health": "Mental health",
    "nhs-long-term-illness": "Long-term illness",
    "nhs-cancer": "Cancer",
    "nhs-cjd": "Creutzfeldt-Jakob disease",
    "nhs-sexual-assault-centre": "Sexual assault centre",
    "nhs-gp-patient": "GP patient records",
    "nhs-gp-deregistered": "GP records (patient left)",
    "blood-traceability": "Blood donation tracing",
    "clinical-trials": "Clinical trials",
    "adoption": "Adoption",
    "looked-after-children": "Children in care",
    "census": "Census answers",
}


def percent(chance: Chance) -> dict[str, str]:
    """The two ends of a range. A blank upper end means the survey does not give one."""
    high = chance.high_percent
    return {
        "chance_low_percent": f"{chance.low_percent:g}",
        "chance_high_percent": "" if high is None else f"{high:g}",
    }


def by_years(points: Sequence[SurveyPoint]) -> list[dict[str, Any]]:
    """The chance for any length of secrecy, so readers can look up their own data."""
    return [
        {
            "years_secret": years,
            "migration_years": migration,
            "migration_finishes": START_YEAR + migration,
            "secret_until": START_YEAR + migration + years,
            **percent(chance_exposed(points, START_YEAR, years, migration)),
        }
        for years in YEARS_SECRET
        for migration in MIGRATION_YEARS
    ]


def describe(record: Retention, period: SecretPeriod) -> dict[str, Any]:
    """The columns that both data-type tables share."""
    return {
        "id": record.id,
        "data_type": record.data_type,
        "measures": record.measures,
        "shortest_years": f"{period.shortest_years:g}",
        "stated_years": f"{period.stated_years:g}",
        "could_be_longer": str(period.could_be_longer).lower(),
    }


def by_data_type(
    points: Sequence[SurveyPoint], records: Sequence[Retention]
) -> list[dict[str, Any]]:
    """The chance for every kind of UK data that has a usable number of years."""
    return [
        {
            **describe(record, period),
            "migration_years": migration,
            "migration_finishes": START_YEAR + migration,
            **percent(chance_for_period(points, START_YEAR, period, migration)),
        }
        for record in records
        for period in [secret_period(record)]
        for migration in MIGRATION_YEARS
    ]


def finish_dates(
    points: Sequence[SurveyPoint], records: Sequence[Retention]
) -> list[dict[str, Any]]:
    """When migration must finish for every kind of data, and whether that has already passed."""
    rows = []
    for record in records:
        period = secret_period(record)
        dates = finish_by(points, period)
        missed = [year < START_YEAR for year in (dates.cautious_year, dates.latest_year)]
        rows.append(
            {
                **describe(record, period),
                "cautious_year": f"{dates.cautious_year:g}",
                "latest_year": f"{dates.latest_year:g}",
                "already_passed": {0: "neither", 1: "cautious year", 2: "both"}[sum(missed)],
            }
        )
    return rows


def group_for_chart(records: Sequence[Retention]) -> list[tuple[SecretPeriod, list[str]]]:
    """Put data types with identical periods on one line of the chart, shortest first."""
    groups: dict[SecretPeriod, list[str]] = {}
    for record in records:
        groups.setdefault(secret_period(record), []).append(CHART_NAMES[record.id])
    return sorted(
        groups.items(), key=lambda group: (group[0].stated_years, group[0].shortest_years)
    )


def draw(
    points: Sequence[SurveyPoint], records: Sequence[Retention], milestones: Sequence[Milestone]
) -> Figure:
    """One bar per kind of data, from now until it no longer needs to be secret."""
    from matplotlib.figure import Figure

    ink, muted, colour = "#1f1e1c", "#6b6963", COLOURS[0]
    label_box = {"facecolor": "white", "edgecolor": "none", "pad": 1.5}
    groups = group_for_chart(records)
    figure = Figure(figsize=(11, 10.5), layout="constrained")
    axes = figure.subplots()
    for place, (period, _) in enumerate(groups):
        shortest, stated = (
            min(START_YEAR + years, CHART_END)
            for years in (period.shortest_years, period.stated_years)
        )
        axes.barh(place, shortest - START_YEAR, left=START_YEAR, height=0.56, color=colour)
        axes.barh(
            place,
            stated - shortest,
            left=shortest,
            height=0.56,
            facecolor="white",
            edgecolor=colour,
            hatch="////",
            linewidth=1,
        )
        years = f"{period.stated_years:g}"
        if period.shortest_years < period.stated_years:
            years = f"{period.shortest_years:g} to {years}"
        text = f"{years} years" + (" or more" if period.could_be_longer else "")
        if stated == CHART_END:
            text += f", to {START_YEAR + period.stated_years:g} →"
            inside = period.shortest_years + START_YEAR >= CHART_END
            axes.text(
                CHART_END - 0.4,
                place,
                text,
                ha="right",
                va="center",
                fontsize=9,
                color="white" if inside else ink,
                bbox=None if inside else label_box,
            )
        else:
            axes.text(
                stated + 0.35,
                place,
                text,
                va="center",
                fontsize=9,
                color=ink,
                bbox=label_box,
                zorder=4,
            )
    for point in points:
        axes.axvline(point.year, color=muted, linewidth=0.9, linestyle=":", zorder=0)
        axes.text(
            point.year,
            -1.25,
            f"by {point.year}\n{point.low_percent:g}–{point.high_percent:g}%",
            ha="center",
            va="center",
            fontsize=9,
            color=ink,
            bbox=label_box,
        )
    axes.text(
        START_YEAR - 0.4,
        -1.25,
        "Experts' average chance that a\ncode-breaking quantum computer exists",
        ha="right",
        va="center",
        fontsize=9,
        color=muted,
    )
    bottom = len(groups)
    for milestone in milestones:
        year = milestone.deadline_year
        if not milestone.id.startswith("ncsc-20") or year is None:
            continue
        axes.plot(
            [year, year], [-0.7, bottom], color=ink, linewidth=1.8, linestyle=(0, (5, 2)), zorder=3
        )
        axes.text(
            year,
            bottom + 0.35,
            str(year),
            ha="center",
            va="center",
            fontsize=9,
            color=ink,
            fontweight="bold",
            bbox=label_box,
            zorder=4,
        )
    axes.text(
        START_YEAR - 0.4,
        bottom + 0.35,
        "NCSC milestones: plan ready by 2028,\nurgent systems by 2031, everything by 2035",
        ha="right",
        va="center",
        fontsize=9,
        color=muted,
    )
    axes.set_yticks(range(len(groups)), [wrap(names) for _, names in groups], fontsize=9)
    axes.set_ylim(bottom + 1.1, -2)
    axes.set_xlim(START_YEAR, CHART_END)
    axes.set_xticks(range(2030, CHART_END, 5))
    axes.tick_params(length=0)
    axes.set_xlabel(
        f"Solid bar: secret for at least this long, counting from 1 January {START_YEAR}.\n"
        "Hatched bar: the source gives two possible lengths, or the length depends on age."
    )
    axes.set_title(
        "How long UK data sent at the start of 2027 would need to stay secret,\n"
        "if it must be secret for as long as it is kept",
        loc="left",
        fontsize=12,
    )
    axes.spines[["top", "right", "bottom"]].set_visible(False)
    return figure


def wrap(names: Sequence[str]) -> str:
    """Join names two to a line, with a capital only at the start or for initials such as VAT."""
    first, *rest = names
    joined = [first, *(n if n[:2].isupper() else n[0].lower() + n[1:] for n in rest)]
    return ",\n".join(", ".join(joined[i : i + 2]) for i in range(0, len(joined), 2))


def write(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    """Write rows as a CSV table."""
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{path.name}: {len(rows)} rows")


def main(arguments: Sequence[str] | None = None) -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=RESULTS, help="folder to write to (default: the results)"
    )
    folder: Path = parser.parse_args(arguments).output
    folder.mkdir(parents=True, exist_ok=True)
    points = survey_points(load_expert_timelines(DATA / "expert_timelines.csv"))
    records = load_retention(DATA / "uk_retention.csv")
    used = [record for record in records if why_left_out(record) is None]
    left_out = [
        {
            "id": record.id,
            "data_type": record.data_type,
            "measures": record.measures,
            "why": why_left_out(record),
        }
        for record in records
        if why_left_out(record) is not None
    ]
    write(folder / BY_YEARS, by_years(points))
    write(folder / BY_DATA_TYPE, by_data_type(points, used))
    write(folder / FINISH_BY, finish_dates(points, used))
    write(folder / LEFT_OUT, left_out)
    draw(points, used, load_milestones(DATA / "uk_milestones.csv")).savefig(folder / CHART, dpi=150)


if __name__ == "__main__":
    main()
