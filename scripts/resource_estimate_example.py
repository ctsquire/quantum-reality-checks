"""Example of the shared cost model: a search over a table with one matching row.

The classical line here is an assumed speed, so this is a demonstration of the method, not a
result. The data-warehouse experiment replaces it with a measured one.
"""

from __future__ import annotations

import csv
import math
from dataclasses import asdict
from pathlib import Path
from random import Random
from typing import Any

from qdk import Context

from reality_checks.shared.resource_estimates import (
    PROFILES,
    LogicalCost,
    fit_costs,
    sweep,
)

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments/shared/results/resource-estimates.csv"
CHART = RESULTS.with_suffix(".png")

FITTED_BITS = range(8, 15)  # tables with real reads that are counted directly, 256 to 16,384 rows
LARGE_BITS = range(10, 41)  # table sizes in the results, about a thousand to a trillion rows
VALUE_BITS = 8
ASSUMED_ROWS_PER_SECOND = 1e9
SHOWN = (
    "qubit_gate_us_e3/surface_code",
    "qubit_gate_ns_e3/surface_code",
    "qubit_gate_ns_e4/surface_code",
    "qubit_maj_ns_e6/floquet_code",
)


def costed_step(context: Context, bits: int) -> LogicalCost:
    """Count one Grover step over a real table of 2^bits fixed random eight-bit values."""
    random = Random(bits)
    table = [255] + [random.randrange(256) for _ in range(2**bits - 1)]
    operation = context.code.RealityChecks.Shared.EstimateCostedStep
    return LogicalCost.from_counts(context.logical_counts(operation, table, VALUE_BITS))


def free_step(context: Context, bits: int) -> LogicalCost:
    """Count one Grover step with free reads. This needs no table, so any size works."""
    operation = context.code.RealityChecks.Shared.EstimateFreeStep
    return LogicalCost.from_counts(context.logical_counts(operation, bits, VALUE_BITS))


def grover_steps(rows: int) -> int:
    """Steps that find a single matching row with near certainty: ⌊(π/4)√N⌋."""
    return math.floor(math.pi / 4 * math.sqrt(rows))


def build() -> list[dict[str, Any]]:
    """Size one step at every table size, then estimate the whole search on every profile."""
    context = Context(project_root=str(ROOT / "quantum/shared"))
    model = fit_costs({2**bits: costed_step(context, bits) for bits in FITTED_BITS})
    steps = {
        "costed": {2**bits: model.predict(2**bits) for bits in LARGE_BITS},
        "free": {2**bits: free_step(context, bits) for bits in LARGE_BITS},
    }
    records = []
    for loading, costs in steps.items():
        searches = {rows: cost.repeated(grover_steps(rows)) for rows, cost in costs.items()}
        records += [
            {"loading": loading, "grover_steps": grover_steps(row.rows), **asdict(row)}
            for row in sweep(searches)
        ]
    return records


def draw(records: list[dict[str, Any]]) -> None:
    """Plot both loading assumptions beside each other for four of the hardware profiles."""
    from matplotlib.figure import Figure

    from reality_checks.shared.charts import plot_break_even

    labels = {profile.name: profile.label for profile in PROFILES}
    rows = [2**bits for bits in LARGE_BITS]
    figure = Figure(figsize=(11, 5.4), layout="constrained")
    panels = figure.subplots(1, 2, sharey=True)
    for axes, loading, title in zip(
        panels,
        ("free", "costed"),
        ("If reading the table were free", "Paying for every read"),
        strict=True,
    ):
        lines = {
            labels[name]: [
                r["runtime_seconds"]
                for r in records
                if r["loading"] == loading and r["profile"] == name
            ]
            for name in SHOWN
        }
        found = plot_break_even(
            axes,
            rows,
            lines,
            [size / ASSUMED_ROWS_PER_SECOND for size in rows],
            "Ordinary computer (assumed 1 billion rows a second)",
        )
        axes.set_title(title)
        print(loading, found)
    panels[1].set_ylabel("")
    handles, names = panels[0].get_legend_handles_labels()
    figure.legend(handles, names, loc="outside lower center", ncols=2, frameon=False)
    figure.savefig(CHART, dpi=150)


if __name__ == "__main__":
    estimates = build()
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(estimates[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(estimates)
    draw(estimates)
