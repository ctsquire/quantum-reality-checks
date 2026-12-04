"""Verify the Python simulator entry point and independently regenerate the resource table."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest
from qdk import Context

from reality_checks.shared.data_loading import estimate_lookup, read_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from data_loading_estimates import RESULTS, ROOT, sweep


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/shared"))


def test_read_row(context: Context) -> None:
    table = (0, 255, 17)
    assert [read_row(context, table, row) for row in range(len(table))] == list(table)
    assert read_row(context, [0], 0) == 0


@pytest.mark.parametrize("table", [[], [-1], [2**63]])
def test_rejects_invalid_words(context: Context, table: list[int]) -> None:
    with pytest.raises(ValueError, match=r"row|63 bits"):
        estimate_lookup(context, table)


@pytest.mark.parametrize("row", [-1, 1])
def test_rejects_invalid_address(context: Context, row: int) -> None:
    with pytest.raises(IndexError, match="Row outside"):
        read_row(context, [3], row)


def test_resource_sweep_reproduces_csv_and_scales_linearly() -> None:
    actual = sweep()
    with RESULTS.open(encoding="utf-8", newline="") as source:
        assert list(csv.DictReader(source)) == [
            {key: str(value) for key, value in row.items()} for row in actual
        ]

    for bits in range(4, 13):
        size = 2**bits
        costed, free = [record for record in actual if record["rows"] == size]
        assert costed["mode"] == "costed"
        assert costed["t_equivalent"] == 4 * (size - 2)
        assert free["mode"] == "free"
        assert free["t_equivalent"] == 0
        assert free["measurements"] == 1
        assert free["logical_qubits"] == bits + 8
