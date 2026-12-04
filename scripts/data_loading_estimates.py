"""Write both lookup models for tables of 16 through 4,096 eight-bit values."""

from __future__ import annotations

import csv
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from random import Random
from typing import Literal

from qdk import Context

from reality_checks.shared.data_loading import estimate_lookup

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments/data-warehouse/results/data-loading.csv"
MODES: tuple[Literal["costed", "free"], ...] = ("costed", "free")


def sweep() -> list[dict[str, str | int]]:
    """Estimate each table twice using identical values, including one full-width word."""
    context = Context(project_root=str(ROOT / "quantum/shared"))
    records: list[dict[str, str | int]] = []
    for address_bits in range(4, 13):
        rows = 2**address_bits
        random = Random(rows)
        table = [255] + [random.randrange(256) for _ in range(rows - 1)]
        for mode in MODES:
            counts = estimate_lookup(context, table, mode)
            records.append(
                {
                    "rows": rows,
                    "value_bits": 8,
                    "mode": mode,
                    **asdict(counts),
                    "t_equivalent": counts.t_equivalent,
                    "qdk_version": version("qdk"),
                    "estimator_api": "qdk.Context.logical_counts",
                }
            )
    return records


if __name__ == "__main__":
    estimates = sweep()
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(estimates[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(estimates)
