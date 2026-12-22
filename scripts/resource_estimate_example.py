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

DIRECT_BITS = range(5, 13)  # table sizes counted directly, 32 to 4,096 rows
LARGE_BITS = range(10, 41, 5)  # table sizes in the results, about a thousand to a trillion rows
ASSUMED_ROWS_PER_SECOND = 1e9
SHOWN = (
    "qubit_gate_us_e3/surface_code",
    "qubit_gate_ns_e3/surface_code",
    "qubit_gate_ns_e4/surface_code",
    "qubit_maj_ns_e6/floquet_code",
)


def step_costs(context: Context, free: bool) -> dict[int, LogicalCost]:
    """Count one Grover step directly at each small size, with fixed random eight-bit values."""
    operation = context.code.RealityChecks.Shared.EstimateTableGroverStep
    costs = {}
    for bits in DIRECT_BITS:
        random = Random(bits)
        table = [255] + [random.randrange(256) for _ in range(2**bits - 1)]
        costs[2**bits] = LogicalCost.from_counts(context.logical_counts(operation, table, 8, free))
    return costs


def grover_steps(rows: int) -> int:
    """Steps that find a single matching row with near certainty: ⌊(π/4)√N⌋."""
    return math.floor(math.pi / 4 * math.sqrt(rows))


def build() -> list[dict[str, Any]]:
    """Fit one step, size the whole search and estimate it on every hardware profile."""
    context = Context(project_root=str(ROOT / "quantum/shared"))
    records = []
    for loading in ("costed", "free"):
        model = fit_costs(step_costs(context, loading == "free"))
        searches = {
            2**bits: model.predict(2**bits).repeated(grover_steps(2**bits)) for bits in LARGE_BITS
        }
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
