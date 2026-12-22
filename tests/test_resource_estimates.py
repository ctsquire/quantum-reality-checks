"""Check the shared cost model: units, growth, long runs, break-even points and the example."""

from __future__ import annotations

import csv
import sys
from dataclasses import fields
from pathlib import Path

import numpy as np
import pytest
from matplotlib.figure import Figure
from qdk import Context
from qdk.estimator import LogicalCounts

import reality_checks.shared.resource_estimates as resource_estimates
from reality_checks.shared.charts import plot_break_even
from reality_checks.shared.resource_estimates import (
    PROFILES,
    Estimate,
    LogicalCost,
    break_even,
    estimate,
    fit_costs,
    sweep,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from resource_estimate_example import (
    FITTED_BITS,
    RESULTS,
    ROOT,
    build,
    costed_step,
    free_step,
)

BY_NAME = {profile.name: profile for profile in PROFILES}
YEAR = 365.25 * 86400


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/shared"))


def test_sweep_of_a_tiny_program_has_the_right_columns_and_types(context: Context) -> None:
    counts = context.logical_counts("{ use q = Qubit[3]; CCNOT(q[0], q[1], q[2]); ResetAll(q); }")
    cost = LogicalCost.from_counts(counts)
    assert (cost.qubits, cost.ccz_gates) == (3, 1)
    results = sweep({1: cost, 2: cost.repeated(2)})
    assert [(row.rows, row.profile) for row in results] == [
        (rows, profile.name) for rows in (1, 2) for profile in PROFILES
    ]
    types = {"int": int, "float": float, "str": str}
    for row in results:
        for field in fields(Estimate):
            assert type(getattr(row, field.name)) is types[str(field.type)], field.name
        assert row.physical_qubits > row.logical_qubits == 3
        assert row.t_count == 4 * row.rows
        assert 0 < row.runtime_seconds < 1


@pytest.mark.parametrize(
    ("reliable", "unreliable"),
    [
        ("qubit_gate_ns_e4/surface_code", "qubit_gate_ns_e3/surface_code"),
        ("qubit_gate_us_e4/surface_code", "qubit_gate_us_e3/surface_code"),
        ("qubit_maj_ns_e6/surface_code", "qubit_maj_ns_e4/surface_code"),
        ("qubit_maj_ns_e6/floquet_code", "qubit_maj_ns_e4/floquet_code"),
    ],
)
def test_runtime_rises_with_error_rate(reliable: str, unreliable: str) -> None:
    cost = LogicalCost(50, ccz_gates=10**6, measurements=10**6)
    good, bad = (estimate(1, cost, BY_NAME[name]) for name in (reliable, unreliable))
    assert bad.runtime_seconds > good.runtime_seconds
    assert bad.code_distance > good.code_distance


def test_extrapolation_matches_a_direct_estimate(context: Context) -> None:
    """Fit the usual sizes, then compare with counting a table four times larger directly.

    Stated tolerance: 1% on physical qubits and runtime for every hardware profile.
    """
    bits = max(FITTED_BITS) + 2
    predicted = fit_costs({2**b: costed_step(context, b) for b in FITTED_BITS}).predict(2**bits)
    direct = costed_step(context, bits)
    assert predicted == direct
    for profile in PROFILES:
        fitted = estimate(2**bits, predicted.repeated(200), profile)
        measured = estimate(2**bits, direct.repeated(200), profile)
        assert fitted.physical_qubits == pytest.approx(measured.physical_qubits, rel=0.01)
        assert fitted.runtime_seconds == pytest.approx(measured.runtime_seconds, rel=0.01)


def test_free_reads_are_counted_directly_at_a_trillion_rows(context: Context) -> None:
    # A fit to small tables would say 49 qubits: the reflection overtakes the read past 2^12.
    assert free_step(context, 12).qubits == 21
    assert free_step(context, 40).qubits == 77


def test_free_step_matches_the_table_version(context: Context) -> None:
    """Free reads must cost the same whether or not a table is supplied."""
    shared = context.code.RealityChecks.Shared
    with_table = context.logical_counts(shared.EstimateTableLoad, list(range(256)), 8, True)
    assert with_table["measurementCount"] == 1
    assert free_step(context, 8).measurements == 2


def test_fit_refuses_costs_that_do_not_follow_the_model() -> None:
    quadratic = {2**bits: LogicalCost(10, t_gates=4**bits) for bits in range(3, 10)}
    with pytest.raises(ValueError, match="expected growth"):
        fit_costs(quadratic)
    with pytest.raises(ValueError, match="at least five"):
        fit_costs({2**bits: LogicalCost(1) for bits in range(4)})
    with pytest.raises(ValueError, match="powers of two"):
        fit_costs({size: LogicalCost(1) for size in (3, 4, 8, 16, 32)})


def test_fit_refuses_negative_predictions() -> None:
    model = fit_costs({2**bits: LogicalCost(100 - bits) for bits in range(5, 12)})
    with pytest.raises(ValueError, match="negative"):
        model.predict(2**200)


def test_fit_refuses_a_near_miss() -> None:
    costs = {2**bits: LogicalCost(10, t_gates=2**bits) for bits in range(8, 15)}
    costs[2**11] = LogicalCost(10, t_gates=2**11 + 2)
    with pytest.raises(ValueError, match="expected growth"):
        fit_costs(costs)


def test_batches_do_not_change_an_estimate(monkeypatch: pytest.MonkeyPatch) -> None:
    cost = LogicalCost(100, t_gates=10**10, ccz_gates=10**9, measurements=10**10)
    for profile in PROFILES:
        batched = estimate(1, cost, profile)
        monkeypatch.setattr(resource_estimates, "BATCH_OPERATIONS", 10**15)
        whole = estimate(1, cost, profile)
        monkeypatch.undo()
        assert batched.code_distance == whole.code_distance
        assert batched.physical_qubits == whole.physical_qubits
        assert batched.runtime_seconds == pytest.approx(whole.runtime_seconds, rel=1e-6)
        assert batched.t_count == pytest.approx(whole.t_count, rel=1e-6)


def test_very_long_runs_do_not_wrap_round(monkeypatch: pytest.MonkeyPatch) -> None:
    profile = BY_NAME["qubit_gate_ns_e3/surface_code"]
    cost = LogicalCost(100, t_gates=10**18)
    assert estimate(1, cost, profile).runtime_seconds > 300 * YEAR
    # The estimator's own clock wraps on the same run, and the cross-check catches it.
    monkeypatch.setattr(resource_estimates, "BATCH_OPERATIONS", 10**19)
    with pytest.raises(OverflowError, match="depth × cycle time"):
        estimate(1, cost, profile)


def test_raising_the_distance_limit_changes_nothing_else() -> None:
    cost = LogicalCost(60, ccz_gates=10**7, measurements=10**7)
    for profile in PROFILES:
        default = LogicalCounts(cost.to_counts()).estimate(
            {"qubitParams": {"name": profile.qubit}, "qecScheme": {"name": profile.code}}
        )
        ours = estimate(1, cost, profile)
        assert ours.physical_qubits == default["physicalCounts"]["physicalQubits"]
        assert ours.runtime_seconds == default["physicalCounts"]["runtime"] / 1e9


def test_rejects_invalid_requests() -> None:
    with pytest.raises(ValueError, match="error budget"):
        estimate(1, LogicalCost(1, t_gates=1), PROFILES[0], 0)
    with pytest.raises(ValueError, match="at least once"):
        LogicalCost(1).repeated(0)


def test_work_done_in_turn_adds_up_but_shares_its_qubits() -> None:
    first = LogicalCost(5, t_gates=1, rotation_depth=2, ccz_gates=3)
    second = LogicalCost(7, t_gates=10, measurements=4)
    both = LogicalCost(7, t_gates=11, rotation_depth=2, ccz_gates=3, measurements=4)
    assert first.then(second) == second.then(first) == both


SIZES = [10, 100, 1000, 10000]


def test_break_even_between_two_sizes() -> None:
    # Quantum c·√N meets classical N where √N = c.
    assert break_even(SIZES, [10 * n**0.5 for n in SIZES], SIZES) == pytest.approx(100)
    assert break_even(SIZES, [30 * n**0.5 for n in SIZES], SIZES) == pytest.approx(900)


def test_break_even_that_never_happens() -> None:
    assert break_even(SIZES, [10.0 * n for n in SIZES], SIZES) is None
    # Ahead for a while, but behind at the largest size: not a lasting win.
    assert break_even(SIZES, [1, 10, 100, 10**6], SIZES) is None


def test_break_even_when_quantum_is_always_ahead() -> None:
    assert break_even(SIZES, [1, 1, 1, 1], SIZES) == 10


def test_break_even_uses_the_last_crossing() -> None:
    assert break_even(SIZES, [1, 1000, 100, 1000], SIZES) == pytest.approx(10**2.5)


@pytest.mark.parametrize("rows", [[], [10, 10, 20, 30], [1, 2]])
def test_break_even_rejects_mismatched_sizes(rows: list[int]) -> None:
    with pytest.raises(ValueError, match="table size"):
        break_even(rows, [1.0] * 4, [1.0] * 4)


def test_chart_marks_break_even_and_uses_plain_labels() -> None:
    axes = Figure().subplots()
    slow, fast = [10.0 * n for n in SIZES], [10 * n**0.5 for n in SIZES]
    found = plot_break_even(axes, SIZES, {"slow": slow, "fast": fast}, SIZES, "ordinary")
    assert found == {"slow": None, "fast": pytest.approx(100)}
    assert (axes.get_xlabel(), axes.get_ylabel()) == ("Rows in table", "Time to answer")
    markers = [line for line in axes.lines if line.get_marker() == "o"]
    assert [np.asarray(line.get_xdata()).tolist() for line in markers] == [[pytest.approx(100)]]
    with pytest.raises(ValueError, match="at most"):
        plot_break_even(axes, SIZES, {str(n): slow for n in range(5)}, SIZES, "ordinary")


def test_example_reproduces_the_committed_csv() -> None:
    with RESULTS.open(encoding="utf-8", newline="") as source:
        assert list(csv.DictReader(source)) == [
            {key: str(value) for key, value in row.items()} for row in build()
        ]
