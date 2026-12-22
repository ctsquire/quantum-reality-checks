"""Check the common-hardware comparison: exact inputs, the 2019 paper, and the committed files."""

from __future__ import annotations

import csv
import sys
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import pytest
from qdk import Context

from reality_checks.shared.resource_estimates import PROFILES, LogicalCost
from reality_checks.uk_quantum_safe.common_hardware import (
    CommonEstimate,
    accounted_cost,
    check_against_paper,
    compare,
    matching_profile,
    published_cost,
    skip_reason,
)
from reality_checks.uk_quantum_safe.evidence import AttackCost, load_attack_costs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from common_hardware import (
    CHECK,
    CHECKED_RETRY_RISK,
    CHECKED_ROW,
    CHECKED_RUN_HOURS,
    ESTIMATES,
    EVIDENCE,
    ROOT,
    SKIPPED,
    build,
    check,
    duration,
    quantity,
    skipped,
    tables,
)

NOTE = ROOT / "experiments/uk-quantum-safe/notes/common-hardware.md"
COSTS = load_attack_costs(EVIDENCE)
BY_ID = {cost.id: cost for cost in COSTS}
USABLE = [cost for cost in COSTS if skip_reason(cost) is None]
FAST = next(p for p in PROFILES if p.name == "qubit_gate_ns_e3/surface_code")

# The stated tolerances for the 2019 paper. The note explains the gaps.
QUBITS_TOLERANCE = 0.15
RUNTIME_TOLERANCE = 0.50


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/uk-quantum-safe"))


@pytest.fixture(scope="module")
def estimates() -> list[CommonEstimate]:
    return build(COSTS)


def as_text(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in record.items()} for record in records]


def committed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


@pytest.mark.parametrize("cost", USABLE, ids=lambda cost: cost.id)
def test_the_qdk_reports_exactly_the_published_totals(context: Context, cost: AttackCost) -> None:
    operation = context.code.RealityChecks.UkQuantumSafe.AccountForPublishedTotals
    supplied = published_cost(cost)
    counts = context.logical_counts(
        operation, supplied.qubits, supplied.t_gates, supplied.ccz_gates
    )
    in_t_gates = cost.gate_type == "T"
    assert counts == {
        "numQubits": cost.logical_qubits,
        "tCount": cost.gate_count if in_t_gates else 0,
        "cczCount": 0 if in_t_gates else cost.gate_count,
        "rotationCount": 0,
        "rotationDepth": 0,
        "ccixCount": 0,
        "measurementCount": 0,
    }


def test_a_changed_total_is_refused(context: Context) -> None:
    class Altered:
        code = context.code

        def logical_counts(self, *arguments: object) -> dict[str, int]:
            counts: dict[str, int] = dict(context.logical_counts(*arguments))
            return {**counts, "cczCount": counts["cczCount"] + 1}

    with pytest.raises(ValueError, match="but was given"):
        accounted_cost(Altered(), LogicalCost(5, ccz_gates=10))


def test_one_row_for_each_usable_estimate_and_profile(estimates: list[CommonEstimate]) -> None:
    assert [(e.id, e.profile) for e in estimates] == [
        (cost.id, profile.name) for cost in USABLE for profile in PROFILES
    ]
    assert len(USABLE) == 24
    assert len(USABLE) + len(skipped(COSTS)) == len(COSTS)


def test_only_rows_with_a_missing_count_are_skipped(context: Context) -> None:
    for record in skipped(COSTS):
        cost = BY_ID[record["id"]]
        assert cost.logical_qubits is None or cost.gate_count is None
        assert ("logical qubit count" in record["reason"]) == (cost.logical_qubits is None)
        assert ("gate count" in record["reason"]) == (cost.gate_count is None)
        assert compare(context, [cost]) == []
        with pytest.raises(ValueError, match=cost.id):
            published_cost(cost)


def test_what_each_runtime_covers_stays_labelled(estimates: list[CommonEstimate]) -> None:
    covers = {e.id: (e.gate_count_basis, e.runtime_covers) for e in estimates}
    assert covers["gidney-ekera-2019-rsa2048"] == ("per_run", "one run")
    assert covers["gidney-2025-rsa2048"] == ("expected", "average total including failed runs")
    assert covers["litinski-2023-ecc256-grid-1us"] == ("per_block", "one block (half of a run)")
    assert covers["litinski-2023-ecc256-single-key"] == ("per_run", "one run")
    assert all(basis == BY_ID[row].gate_count_basis for row, (basis, _) in covers.items())


def test_the_2019_paper_is_matched_within_the_stated_tolerance() -> None:
    paper = BY_ID[CHECKED_ROW]
    assert (paper.physical_qubits, paper.physical_error_rate) == (20_000_000, 0.001)
    assert (paper.cycle_time_us, paper.reaction_time_us) == (1, 10)
    own, reaction_limited = check_against_paper(paper, FAST, CHECKED_RETRY_RISK)
    for result in (own, reaction_limited):
        print(f"{result}: {result.runtime_hours / CHECKED_RUN_HOURS:.2f} × the paper's time")
        assert result.code_distance == 27  # the paper's own choice
        assert result.physical_qubits == pytest.approx(20_000_000, rel=QUBITS_TOLERANCE)
    assert reaction_limited.runtime_hours == pytest.approx(CHECKED_RUN_HOURS, rel=RUNTIME_TOLERANCE)
    # The estimator's own time is outside the tolerance. The note says so and explains why.
    assert own.runtime_hours / CHECKED_RUN_HOURS == pytest.approx(11.9, abs=0.05)


def test_the_check_uses_the_papers_figures_from_the_dataset() -> None:
    notes = BY_ID[CHECKED_ROW].notes
    assert f"{CHECKED_RUN_HOURS} hours" in notes
    assert f"{CHECKED_RETRY_RISK:.0%} retry risk" in notes


def test_one_round_of_error_checking_takes_the_papers_time() -> None:
    changes = dict(matching_profile(BY_ID[CHECKED_ROW], FAST).changes)
    gate, measurement = (
        int(changes[name].split()[0]) for name in ("twoQubitGateTime", "oneQubitMeasurementTime")
    )
    assert 4 * gate + 2 * measurement == 1000
    with pytest.raises(ValueError, match="whole-nanosecond"):
        matching_profile(replace(BY_ID[CHECKED_ROW], cycle_time_us=0.0011), FAST)
    with pytest.raises(ValueError, match="no cycle time"):
        matching_profile(replace(BY_ID[CHECKED_ROW], cycle_time_us=None), FAST)
    with pytest.raises(ValueError, match="no reaction time"):
        check_against_paper(replace(BY_ID[CHECKED_ROW], reaction_time_us=None), FAST, 0.31)


def test_the_committed_files_are_reproduced(estimates: list[CommonEstimate]) -> None:
    assert as_text([asdict(e) for e in estimates]) == committed(ESTIMATES)
    assert as_text(skipped(COSTS)) == committed(SKIPPED)
    assert as_text(check(COSTS)) == committed(CHECK)


def test_the_note_shows_the_generated_tables(estimates: list[CommonEstimate]) -> None:
    note = NOTE.read_text(encoding="utf-8")
    for table in tables(COSTS, estimates):
        assert table in note


def test_rounding_for_the_note() -> None:
    assert [quantity(n) for n in (11033, 897864, 25157404)] == ["11,000", "900,000", "25 million"]
    assert quantity(126e9, 3) == "126 billion"
    assert [duration(h) for h in (0.81, 24.4, 67.2)] == ["49 minutes", "1 day", "2.8 days"]
    with pytest.raises(ValueError, match="Too small"):
        quantity(0.5)
