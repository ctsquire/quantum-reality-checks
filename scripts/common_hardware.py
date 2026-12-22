"""Size the published attack estimates on common hardware, and print the tables in the note.

Writes three files to ``experiments/uk-quantum-safe/results``: every estimate, the rows that could
not be used, and the check against the 2019 paper.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from qdk import Context

from reality_checks.shared.resource_estimates import ESTIMATOR_API, PROFILES, QDK_VERSION
from reality_checks.uk_quantum_safe.common_hardware import (
    CommonEstimate,
    check_against_paper,
    compare,
    skip_reason,
)
from reality_checks.uk_quantum_safe.evidence import AttackCost, load_attack_costs

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "experiments/uk-quantum-safe/data/attack_costs.csv"
RESULTS = ROOT / "experiments/uk-quantum-safe/results"
ESTIMATES = RESULTS / "common-hardware.csv"
SKIPPED = RESULTS / "common-hardware-skipped.csv"
CHECK = RESULTS / "common-hardware-check.csv"

FAST = "qubit_gate_ns_e3/surface_code"  # closest to what most of the papers assume

CHECKED_ROW = "gidney-ekera-2019-rsa2048"
# From Table 3 of the paper (arXiv:1905.09749v3). The dataset has them in that row's notes.
CHECKED_RUN_HOURS = 5.1
CHECKED_RETRY_RISK = 0.31

# What each published time covers, as shown in the note.
PUBLISHED_TIME_COVERS = {
    "per_run": "one run",
    "expected": "with failed runs",
    "average_many_keys": "average for each of many keys",
    "not_stated": "basis not stated",
}


def build(costs: Sequence[AttackCost]) -> list[CommonEstimate]:
    """Every usable row on every hardware profile."""
    return compare(Context(project_root=str(ROOT / "quantum/uk-quantum-safe")), costs)


def skipped(costs: Iterable[AttackCost]) -> list[dict[str, Any]]:
    """The rows left out, and why."""
    return [{"id": c.id, "reason": skip_reason(c)} for c in costs if skip_reason(c)]


def check(costs: Iterable[AttackCost]) -> list[dict[str, Any]]:
    """The 2019 paper's own assumptions, beside its own answer for one run."""
    row = next(cost for cost in costs if cost.id == CHECKED_ROW)
    base = next(profile for profile in PROFILES if profile.name == FAST)
    assert row.physical_qubits is not None
    return [
        {
            "id": row.id,
            **asdict(result),
            "paper_physical_qubits": row.physical_qubits,
            "paper_runtime_hours": CHECKED_RUN_HOURS,
            "physical_qubits_ratio": round(result.physical_qubits / row.physical_qubits, 3),
            "runtime_ratio": round(result.runtime_hours / CHECKED_RUN_HOURS, 3),
            "error_budget": CHECKED_RETRY_RISK,
            "qdk_version": QDK_VERSION,
            "estimator_api": ESTIMATOR_API,
        }
        for result in check_against_paper(row, base, CHECKED_RETRY_RISK)
    ]


# --- Tables for the note ------------------------------------------------------------------------


def label(cost: AttackCost) -> str:
    """The authors, year, design and curve of a row, such as 'Cain and others 2026, balanced'."""
    authors = cost.source.title.rpartition("(")[2].rstrip(")")
    variant = cost.variant[0].lower() + cost.variant[1:]
    return f"{authors} {cost.year}, {variant}" + (f" ({cost.curve})" if cost.curve else "")


def quantity(value: float, figures: int = 2) -> str:
    """A rounded number in words: 25157404 becomes '25 million'."""
    for size, word in ((1e9, " billion"), (1e6, " million"), (1, "")):
        if value >= size:
            return f"{float(f'{value / size:.{figures}g}'):,g}{word}"
    raise ValueError(f"Too small to print: {value}")


def duration(hours: float) -> str:
    """Two significant figures, in the largest unit that keeps the number above 1."""
    units = ((24 * 365.25, "year"), (24, "day"), (1, "hour"), (1 / 60, "minute"))
    size, unit = next(u for u in units if hours >= u[0])
    number = f"{float(f'{hours / size:.2g}'):,g}"
    return f"{number} {unit}" + ("" if number == "1" else "s")


def markdown(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def paper_table(
    costs: Iterable[AttackCost], estimates: Iterable[CommonEstimate], target: str, basis: str
) -> str:
    """The rows whose gate counts cover the same thing, on the one profile the note focuses on."""
    found = {e.id: e for e in estimates if e.profile == FAST}
    lines = []
    for cost in costs:
        if cost.id not in found or (cost.target, cost.gate_count_basis) != (target, basis):
            continue
        common = found[cost.id]
        papers = ["not given", "not given"]
        if cost.physical_qubits and cost.runtime_hours and cost.runtime_basis:
            limit = "under " if cost.counts_bound == "upper_bound" else ""
            covers = PUBLISHED_TIME_COVERS[cost.runtime_basis]
            papers = [
                limit + quantity(cost.physical_qubits),
                f"{duration(cost.runtime_hours)} ({covers})",
            ]
        lines.append(
            [
                label(cost),
                f"{common.logical_qubits:,}",
                f"{quantity(common.gate_count, 3)} {common.gate_type}",
                *papers,
                quantity(common.physical_qubits),
                duration(common.runtime_hours),
            ]
        )
    header = ["Paper and design", "Logical qubits", "Costly gates", "Paper: physical qubits"]
    header += ["Paper: time", "Common: physical qubits", "Common: time"]
    return markdown(header, lines)


def hardware_table(estimates: Iterable[CommonEstimate], row_ids: Sequence[str]) -> str:
    """The same rows on all eight hardware profiles."""
    found = {(e.id, e.profile): e for e in estimates}
    return markdown(
        ["Hardware", "RSA-2048: qubits", "RSA-2048: time", "ECC-256: qubits", "ECC-256: time"],
        [
            [profile.label]
            + [
                text
                for row_id in row_ids
                for e in [found[row_id, profile.name]]
                for text in (quantity(e.physical_qubits), duration(e.runtime_hours))
            ]
            for profile in PROFILES
        ],
    )


def tables(costs: Sequence[AttackCost], estimates: Sequence[CommonEstimate]) -> list[str]:
    """Every generated table in the note."""
    sections = [("RSA-2048", "per_run"), ("RSA-2048", "expected")]
    sections += [("ECC-256", "per_run"), ("ECC-256", "per_block")]
    return [
        *(paper_table(costs, estimates, target, basis) for target, basis in sections),
        hardware_table(estimates, ("gidney-2025-rsa2048", "babbush-2026-ecc256-fewqubits")),
    ]


def write(path: Path, records: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    evidence = load_attack_costs(EVIDENCE)
    results = build(evidence)
    write(ESTIMATES, [asdict(result) for result in results])
    write(SKIPPED, skipped(evidence))
    write(CHECK, check(evidence))
    print("\n\n".join(tables(evidence, results)))
