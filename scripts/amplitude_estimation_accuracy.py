"""Check amplitude estimation on known answers: is it right as often as it says, and how fast?"""

from __future__ import annotations

import csv
import math
from functools import partial
from importlib.metadata import version
from pathlib import Path

from qdk import Context

from reality_checks.shared.amplitude_estimation import estimate_amplitude

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments/shared/results/amplitude-estimation.csv"
CHART = RESULTS.with_suffix(".png")

SHARES = (0.1, 0.3, 0.5, 0.9)
PRECISIONS = (0.05, 0.02, 0.01, 0.005, 0.002)
RUNS = 40
ALPHA = 0.05


def random_sample_size(share: float, epsilon: float) -> int:
    """Rows a simple random sample needs for the same 95% precision (normal approximation)."""
    return math.ceil(1.959964**2 * share * (1 - share) / epsilon**2)


def sweep() -> list[dict[str, str | int | float]]:
    """Estimate each share repeatedly on the Q# simulator, with one seed for the whole sweep."""
    context = Context(project_root=str(ROOT / "quantum/shared"))
    context.set_quantum_seed(3)
    rotation = context.code.RealityChecks.Shared.CountGoodRotation
    records: list[dict[str, str | int | float]] = []
    for share in SHARES:
        theta = math.asin(math.sqrt(share))
        for epsilon in PRECISIONS:
            results = [
                estimate_amplitude(partial(rotation, theta), epsilon, ALPHA) for _ in range(RUNS)
            ]
            records.append(
                {
                    "true_share": share,
                    "target_precision": epsilon,
                    "confidence": 1 - ALPHA,
                    "runs": RUNS,
                    "runs_containing_truth": sum(r.low <= share <= r.high for r in results),
                    "largest_error": round(max(abs(r.estimate - share) for r in results), 6),
                    "mean_oracle_calls": round(sum(r.oracle_calls for r in results) / RUNS, 1),
                    "largest_grover_steps": max(r.largest_power for r in results),
                    "random_sample_size": random_sample_size(share, epsilon),
                    "qdk_version": version("qdk"),
                    "simulator": "qdk.Context sparse state",
                }
            )
    return records


def draw(records: list[dict[str, str | int | float]]) -> None:
    """Plot the average cost at each precision beside a random sample of the same quality."""
    from matplotlib.figure import Figure

    figure = Figure(figsize=(7, 4.5), layout="constrained")
    axes = figure.subplots()
    for column, label, colour in (
        ("mean_oracle_calls", "Amplitude estimation (simulated)", "#2a78d6"),
        ("random_sample_size", "Random sample (formula)", "#eb6834"),
    ):
        means = [
            sum(float(r[column]) for r in records if r["target_precision"] == epsilon) / len(SHARES)
            for epsilon in PRECISIONS
        ]
        axes.plot([100 * e for e in PRECISIONS], means, "o-", color=colour, label=label)
    axes.set(
        xscale="log",
        yscale="log",
        xlabel="Target precision (± percentage points, finer to the right)",
        ylabel="Reads needed (average over four shares)",
        title="Finer estimates cost amplitude estimation less extra work",
    )
    ticks = [100 * e for e in PRECISIONS]
    axes.set_xticks(ticks, [f"±{tick:g}" for tick in ticks])
    axes.minorticks_off()
    axes.invert_xaxis()
    axes.grid(alpha=0.25)
    axes.spines[["top", "right"]].set_visible(False)
    axes.legend(frameon=False)
    figure.savefig(CHART, dpi=160)


if __name__ == "__main__":
    measurements = sweep()
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(measurements[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(measurements)
    draw(measurements)
