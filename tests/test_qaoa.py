"""Check QAOA against separate references, and rebuild the committed results."""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from itertools import product
from pathlib import Path
from random import Random
from typing import Any

import duckdb
import numpy as np
import numpy.typing as npt
import pytest
from qdk import Context
from scipy.linalg import expm

from reality_checks.query_optimiser.joins import random_query
from reality_checks.query_optimiser.qaoa import (
    AngleSearch,
    Problem,
    best_of,
    chance_needed,
    circuit_cost,
    improve,
    pair_rounds,
    runs_for_certainty,
    sample,
    search_angles,
    starting_points,
)
from reality_checks.query_optimiser.qubo import Cost, Qubo, bits_to_order, encode, order_to_bits

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from qaoa_join_order import (
    ANGLES,
    AVERAGE,
    BEST_ORDER,
    BREAK_EVEN,
    COSTS,
    DEPTHS,
    DP_STEP,
    DUCKDB_STEP,
    OUTCOMES,
    ROOT,
    SAMPLES,
    SEED,
    SHOTS,
    SHOWN,
    STARTS,
    TIMED_TABLES,
    TIMINGS,
    angles_of,
    break_even,
    cases,
    cost,
    draw,
    measure,
    order_costs,
    position,
    read,
    six_digits,
    small_queries,
    star_query,
    time_planning,
)

State = npt.NDArray[np.complex128]
QUERIES = {query.name: query for _, query in small_queries()}
FEWER = 10
FIXED = {1: [0.35, 2.76], 2: [0.4, 1.9, 0.7, 2.3]}


@pytest.fixture(scope="module")
def context() -> Context:
    return Context(project_root=str(ROOT / "quantum/query-optimiser"))


@pytest.fixture(scope="module")
def outcomes() -> list[dict[str, Any]]:
    # The five-table circuit is slow, so it runs a few times. The QAOA workflow runs it in full.
    return measure({**SHOTS, 5: FEWER})


def as_text(records: Sequence[dict[str, Any]]) -> list[dict[str, str]]:
    return [{key: str(value) for key, value in record.items()} for record in records]


def on_qubit(matrix: list[list[float]], qubit: int, count: int) -> npt.NDArray[np.float64]:
    """A one-qubit matrix acting on one of several qubits. Qubit 0 is the lowest bit."""
    whole = np.eye(1)
    for place in reversed(range(count)):
        whole = np.kron(whole, np.array(matrix) if place == qubit else np.eye(2))
    return whole


def reference_state(qubo: Qubo, angles: Sequence[float]) -> State:
    """The state after the circuit, from whole matrices and sharing no code with ``Problem``.

    The score is built from its yes/no form, one operator per choice, and both layers are matrix
    exponentials. It includes the constant, which only turns the whole state by a common phase.
    """
    count = len(qubo.choices)
    yes = [on_qubit([[0, 0], [0, 1]], qubit, count) for qubit in range(count)]
    score = qubo.offset * np.eye(1 << count)
    for (a, b), weight in np.ndenumerate(qubo.coefficients):
        score += weight * yes[a] @ yes[b]
    mixer = sum(on_qubit([[0, 1], [1, 0]], qubit, count) for qubit in range(count))
    state = np.full(1 << count, 2 ** (-count / 2), dtype=np.complex128)
    depth = len(angles) // 2
    for gamma, beta in zip(angles[:depth], angles[depth:], strict=True):
        state = np.exp(-1j * gamma * np.diag(score) / qubo.penalty) * state
        state = expm(-1j * beta * mixer) @ state
    return state


def circuit_state(context: Context, problem: Problem, angles: Sequence[float]) -> State:
    """The state of the Q# circuit just before it is measured. Qubit 0 is the lowest bit."""
    depth, count = len(angles) // 2, problem.qubits

    def doubles(values: Sequence[float]) -> str:
        return "[" + ", ".join(f"{value:.17f}" for value in values) + "]"

    pairs = "[" + ", ".join(str(pair) for pair in problem.pairs) + "]"
    arguments = ", ".join(
        [
            doubles(angles[:depth]),
            doubles(angles[depth:]),
            doubles(problem.fields),
            pairs,
            doubles(problem.couplings),
        ]
    )
    context.eval(f"use qubits = Qubit[{count}];")
    context.eval(f"RealityChecks.QueryOptimiser.PrepareQaoa({arguments}, qubits);")
    dump = np.array(context.dump_machine().as_dense_state(), dtype=np.complex128)
    context.eval("ResetAll(qubits);")
    # The QDK puts qubit 0 in the highest bit.
    reversed_bits = [int(f"{place:0{count}b}"[::-1], 2) for place in range(1 << count)]
    return dump[reversed_bits]


CASES = [
    pytest.param(name, cost, depth, id=f"{name}-{cost}-{depth}")
    for name, cost in (("Q3", "log"), ("Q11", "c_out"), ("Q10", "log"), ("Q21", "c_out"))
    for depth in FIXED
]


@pytest.mark.parametrize(("name", "cost", "depth"), CASES)
def test_the_circuit_and_its_fast_copy_match_a_separate_reference(
    name: str, cost: Cost, depth: int
) -> None:
    query, angles = QUERIES[name], FIXED[depth]
    qubo = encode(query, cost)
    problem = Problem.from_qubo(qubo, len(query.tables))
    expected = reference_state(qubo, angles)
    context = Context(project_root=str(ROOT / "quantum/query-optimiser"))
    for state in (problem.state(angles), circuit_state(context, problem, angles)):
        # Equal up to one common phase, which cannot be measured.
        assert abs(np.vdot(expected, state)) == pytest.approx(1, abs=1e-9)


@pytest.mark.parametrize(("name", "cost"), [("Q3", "c_out"), ("Q11", "log"), ("Q10", "log")])
def test_the_average_score_of_one_layer_matches_the_reference(
    context: Context, name: str, cost: Cost
) -> None:
    query = QUERIES[name]
    qubo = encode(query, cost)
    problem = Problem.from_qubo(qubo, len(query.tables))
    scores = qubo.every_energy()
    expected = float(np.abs(reference_state(qubo, FIXED[1])) ** 2 @ scores)
    constant = qubo.to_ising().constant
    found = constant + qubo.penalty * problem.mean_energy(FIXED[1])
    measured = float(np.abs(circuit_state(context, problem, FIXED[1])) ** 2 @ scores)
    print(f"{name} {cost}: reference {expected:.6g}, fast copy {found:.6g}, Q# {measured:.6g}")
    assert found == pytest.approx(expected, rel=1e-9)
    assert measured == pytest.approx(expected, rel=1e-9)
    assert abs(expected - scores.mean()) > 0.1 * qubo.penalty  # the angles do something


@pytest.mark.parametrize("tables", range(3, 11))
def test_pairs_in_a_round_share_no_qubit_and_cover_the_score(tables: int) -> None:
    rounds = pair_rounds(tables)
    for one in rounds:
        used = [qubit for pair in one for qubit in pair]
        assert len(used) == len(set(used))
    pairs = [pair for one in rounds for pair in one]
    assert len(pairs) == len(set(pairs))
    couplings = encode(random_query(tables, "star", Random(1)), "log").to_ising().couplings
    assert set(zip(*map(np.ndarray.tolist, np.nonzero(couplings)), strict=True)) <= set(pairs)
    assert len(rounds) == tables - 1 + tables % 2 + min(2, tables - 3)


@pytest.mark.parametrize("depth", [1, 3])
@pytest.mark.parametrize("tables", [3, 4, 5, 8])
def test_the_counted_work_is_the_work_expected(context: Context, tables: int, depth: int) -> None:
    query = random_query(tables, "star", Random(1))
    problem = Problem.from_qubo(encode(query, "log"), tables, simulate=False)
    work = circuit_cost(context, problem, depth)
    joins, qubits = tables - 2, tables * (tables - 2)
    pairs = joins * tables * (tables - 1) // 2 + (joins - 1) * tables
    assert (work.qubits, work.measurements) == (qubits, qubits)
    assert work.rotations == depth * (pairs + 2 * qubits)
    assert work.rotation_depth == depth * (len(pair_rounds(tables)) + 2)
    assert (work.t_gates, work.ccz_gates, work.ccix_gates) == (0, 0, 0)


def test_a_score_with_unexpected_links_is_refused() -> None:
    qubo = encode(QUERIES["Q10"], "log")
    coefficients = qubo.coefficients.copy()
    coefficients[0, 5] = 1.0  # one table in join 1 with a different table in join 2
    with pytest.raises(ValueError, match="does not"):
        Problem.from_qubo(Qubo(qubo.choices, coefficients, qubo.offset, qubo.penalty), 4)


def test_a_problem_without_simulation_has_no_state() -> None:
    problem = Problem.from_qubo(encode(QUERIES["Q3"], "log"), 3, simulate=False)
    with pytest.raises(ValueError, match="without simulation"):
        problem.state(FIXED[1])


@pytest.mark.parametrize(
    ("bits", "reason"),
    [
        ([0, 0, 0, 0, 0, 0, 0, 0], "nothing is joined"),
        ([1, 1, 1, 1, 1, 1, 1, 1], "every table at once"),
        ([1, 0, 0, 0, 1, 1, 1, 0], "one table in the first join"),
        ([1, 1, 0, 0, 1, 1, 0, 0], "nothing added in the second join"),
        ([1, 1, 0, 0, 1, 0, 1, 1], "a table leaves"),
    ],
)
def test_answers_that_break_a_rule_are_not_read_as_an_order(bits: list[int], reason: str) -> None:
    assert bits_to_order(bits, 4) is None, reason


def test_a_measured_answer_reads_back_as_the_order_it_describes(context: Context) -> None:
    """Steer every qubit to a chosen valid answer, so that the bit order is checked too."""
    order = (1, 3, 0, 2)
    wanted = order_to_bits(order)
    fields = tuple(1.0 if bit else -1.0 for bit in wanted)
    problem = Problem(4, fields, (), (), None)
    answers = sample(context, problem, [math.pi / 4, -math.pi / 4], 5, 1)
    assert [bits_to_order(answer, 4) for answer in answers.tolist()] == [order] * 5


def test_best_of_matches_trying_every_combination() -> None:
    costs, chances = [30.0, 10.0, 20.0, 10.0], [0.1, 0.05, 0.3, 0.05]
    outcomes = [*zip(costs, chances, strict=True), (math.inf, 0.5)]
    totals: dict[float, float] = {}
    for draws in product(outcomes, repeat=3):
        cheapest = min(paid for paid, _ in draws)
        totals[cheapest] = totals.get(cheapest, 0) + math.prod(chance for _, chance in draws)
    found = best_of(chances, costs, 3)
    assert found.chance_of_best == pytest.approx(totals[10.0])
    assert found.chance_of_nothing == pytest.approx(totals[math.inf])
    assert totals[10.0] < 0.5 < totals[10.0] + totals[20.0]
    assert found.median_cost == 20
    assert best_of([0.01], [5.0], 3).median_cost is None


def test_runs_and_chances_needed_undo_each_other() -> None:
    runs = runs_for_certainty(1 / 12)
    assert 1 - (11 / 12) ** math.ceil(runs) >= 0.99 > 1 - (11 / 12) ** math.floor(runs)
    assert chance_needed(100) == pytest.approx(1 - 0.01 ** (1 / 100))
    assert chance_needed(0.9) is None
    assert runs_for_certainty(1.0) == 1


# --- The committed files ------------------------------------------------------------------------


def test_recorded_angles_give_the_recorded_scores_and_cannot_be_nudged_lower() -> None:
    """Different machines may settle on different angles, so the search is not repeated in full.

    Instead, the recorded angles must give the recorded score exactly, and a fresh search that
    starts from them must not find a meaningfully better one close by. With four or five tables,
    every extra layer must also earn its place: an idle layer would mean the search got stuck.
    """
    recorded = read(ANGLES)
    expected = [
        (query.name, score, goal, str(depth)) for query, score, goal in cases() for depth in DEPTHS
    ]
    names = ("query", "score", "tuned_for", "depth")
    assert [tuple(row[name] for name in names) for row in recorded] == expected
    previous: dict[tuple[str, str, str], float] = {}
    for row in recorded:
        query = QUERIES[row["query"]]
        problem = Problem.from_qubo(
            encode(query, "log" if row["score"] == "log" else "c_out"), len(query.tables)
        )
        angles = angles_of(row)
        assert problem.energies is not None
        assert six_digits(problem.mean_energy(angles)) == row["average_score"]
        assert six_digits(float(problem.energies.min())) == row["lowest_score"]
        starts, lowest = (
            (STARTS[len(query.tables)] + (row["depth"] != "1")),
            float(row["lowest_score"]),
        )
        assert int(row["starts"]) == starts < int(row["evaluations"])
        if row["tuned_for"] == BEST_ORDER:
            continue
        key = (row["query"], row["score"], row["tuned_for"])
        score = float(row["average_score"])
        gain = 0.01 if len(query.tables) > 3 else 0
        assert score <= previous.get(key, 0) + gain * lowest, row
        previous[key] = score
        assert improve(problem, angles)[0] >= score + 0.005 * lowest, row


def test_the_search_counts_every_value_it_asks_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """The values used to find each slope count too. They are most of the work."""
    asked = 0
    plain_average = Problem.mean_energy

    def counted(problem: Problem, angles: Sequence[float] | npt.NDArray[np.float64]) -> float:
        nonlocal asked
        asked += 1
        return plain_average(problem, angles)

    monkeypatch.setattr(Problem, "mean_energy", counted)
    problem = Problem.from_qubo(encode(QUERIES["Q3"], "log"), 3)
    for depth in (1, 2):
        asked = 0
        evaluations = improve(problem, FIXED[depth])[2]
        assert evaluations == asked > 2 * depth + 1


def test_a_fresh_five_layer_search_for_five_tables_is_no_better_than_the_recorded_one() -> None:
    """The largest search of all, from two new points and the stretched four-layer angles."""
    problem = Problem.from_qubo(encode(QUERIES["Q2"], "log"), 5)
    four, five = (row for row in read(ANGLES) if row["query"] == "Q2" and row["depth"] in "45")
    shallower = AngleSearch(tuple(angles_of(four)), 0, 0)
    found = search_angles(problem, 5, 2, SEED + 1, shallower)
    lowest = float(five["lowest_score"])
    assert problem.mean_energy(found.angles) == pytest.approx(
        float(five["average_score"]), abs=-0.01 * lowest
    )


def test_starting_points_are_ramps_whole_turns_and_the_stretched_shallower_angles() -> None:
    shallower = AngleSearch((0.2, 0.6, -0.5, -0.3), 0, 0)
    *points, last = starting_points(3, 6, SEED, shallower)
    assert last == pytest.approx([0.2, 0.4, 0.6, -0.5, -0.4, -0.3])
    assert len(points) == 6 == len(starting_points(3, 6, SEED))
    for ramp in points[::2]:
        gammas, betas = np.split(ramp, 2)
        assert (gammas > 0).all()
        assert (np.diff(gammas) > 0).all()
        assert gammas[-1] < 1.5
        assert (betas < 0).all()
        assert (np.diff(betas) > 0).all()
        assert betas[0] > -0.9
    anywhere = np.array(points[1::2])
    assert anywhere[:, :3].max() > 1.5  # these gammas are not limited to the ramps' range


def test_ramps_find_what_whole_turn_starts_miss() -> None:
    """Without the ramps, four tables and five layers end up well short with this many starts."""
    problem = Problem.from_qubo(encode(QUERIES["Q10"], "c_out"), 4)
    points = starting_points(5, 12, SEED)
    ramps, anywhere = (min(improve(problem, x)[0] for x in points[i::2]) for i in (0, 1))
    print(f"Ramps reach {ramps:.4f}, whole-turn starts {anywhere:.4f}")
    assert problem.energies is not None
    assert ramps < anywhere + 0.02 * problem.energies.min()
    found = problem.mean_energy(search_angles(problem, 5, 12, SEED).angles)
    assert found == pytest.approx(min(ramps, anywhere), abs=1e-3)


@pytest.mark.parametrize("name", ["Q3", "Q11", "Q10", "Q21"])
def test_a_fresh_one_layer_search_finds_the_recorded_score(name: str) -> None:
    """One layer has only two angles and 30 starts, so every machine should find the same best."""
    query = QUERIES[name]
    problem = Problem.from_qubo(encode(query, "log"), len(query.tables))
    found = search_angles(problem, 1, STARTS[len(query.tables)], SEED)
    row = next(row for row in read(ANGLES) if row["query"] == name)
    assert problem.mean_energy(found.angles) == pytest.approx(
        float(row["average_score"]), abs=0.001
    )


def test_results_can_be_rebuilt_exactly(outcomes: list[dict[str, Any]]) -> None:
    """All but the five-table counts, which the QAOA workflow rebuilds."""
    recorded = read(OUTCOMES)
    counts = ("runs", "runs_best_order", "runs_valid_order", "tens_with_best_order")
    skipped = (*counts, "tens_with_no_order")
    for rebuilt, row in zip(as_text(outcomes), recorded, strict=True):
        if row["tables"] == "5" and row["method"] == "QAOA":
            assert (rebuilt["runs"], row["runs"]) == (str(FEWER), str(SHOTS[5]))
            rebuilt = rebuilt | {name: row[name] for name in skipped}
        assert rebuilt == row


def test_samples_from_the_circuit_agree_with_the_exact_chances(
    outcomes: list[dict[str, Any]],
) -> None:
    """Counts from the Q# circuit must be within four standard deviations, plus one."""
    names = ("runs", "runs_best_order", "runs_valid_order", "tens_with_best_order")
    recorded: list[dict[str, Any]] = [
        {**row, **{name: int(row[name]) for name in names}}
        for row in read(OUTCOMES)
        if row["method"] == "QAOA"
    ]
    checked = 0
    for row in [*recorded, *(row for row in outcomes if row["method"] == "QAOA")]:
        for name in ("best", "valid"):
            chance, runs = float(row[f"chance_of_{name}_order"]), row["runs"]
            allowed = 4 * math.sqrt(runs * chance * (1 - chance)) + 1
            assert abs(row[f"runs_{name}_order"] - runs * chance) <= allowed, row
            checked += 1
        tens, chance = row["runs"] // SAMPLES, float(row["best_of_10_is_best_order"])
        allowed = 4 * math.sqrt(tens * chance * (1 - chance)) + 1
        assert abs(row["tens_with_best_order"] - tens * chance) <= allowed, row
    assert checked == 4 * len(read(ANGLES))


def test_guessing_controls_follow_from_counting(outcomes: list[dict[str, Any]]) -> None:
    for row in outcomes:
        orders = math.factorial(row["tables"]) // 2
        if row["method"] == "random valid order":
            assert float(row["chance_of_best_order"]) == pytest.approx(1 / orders, rel=1e-5)
            assert float(row["chance_of_valid_order"]) == 1
        elif row["method"] == "random yes/no choices":
            expected = orders / 2 ** row["qubits"]
            assert float(row["chance_of_valid_order"]) == pytest.approx(expected, rel=1e-5)
    for query in QUERIES.values():
        costs = order_costs(query)
        lowest = min(costs.values())
        assert sum(paid <= lowest * (1 + 1e-9) for paid in costs.values()) == 1
        assert len({position(order) for order in costs}) == len(costs)


def test_costs_can_be_rebuilt_exactly() -> None:
    assert as_text(cost()) == read(COSTS)


def test_the_steps_explain_the_estimated_time() -> None:
    """One step of a surface code is (4 two-qubit gates + 2 measurements) × the code distance."""
    nanoseconds = {"qubit_gate_ns": 4 * 50 + 2 * 100, "qubit_gate_us": 4 * 100_000 + 2 * 100_000}
    checked = 0
    for row in read(COSTS):
        one = nanoseconds.get(row["qubit_type"][:13])
        if one is None:
            continue
        rounds, t_gates = int(row["rotation_depth"]), int(row["t_gates_per_rotation"])
        counted = int(row["rotations"]) + int(row["measurements"]) + rounds * t_gates
        fewest = rounds * (t_gates + 1) + 1
        assert (int(row["steps"]), int(row["steps_if_parallel"])) == (counted, fewest)
        step = one * int(row["code_distance"]) / 1e9
        assert float(row["runtime_seconds"]) == pytest.approx(counted * step)
        assert float(row["runtime_seconds_if_parallel"]) == pytest.approx(fewest * step, rel=1e-5)
        checked += 1
    assert checked == len(read(COSTS)) // 2


def test_break_even_follows_from_the_costs_and_timings() -> None:
    rebuilt = break_even()
    assert as_text(rebuilt) == read(BREAK_EVEN)
    for row in rebuilt:
        needed = row["chance_needed_to_match_duckdb"]
        assert (needed == "impossible") == (float(row["ms_per_run"]) > row["duckdb_ms"])


def test_timings_come_from_one_ci_run_and_cover_every_size() -> None:
    rows = read(TIMINGS)
    assert len({row["source"] for row in rows}) == 1
    assert rows[0]["source"].startswith("GitHub Actions run ")
    assert {row["duckdb_version"] for row in rows} == {duckdb.__version__}
    assert [(int(row["tables"]), row["step"]) for row in rows] == [
        (tables, step) for tables in TIMED_TABLES for step in (DUCKDB_STEP, DP_STEP)
    ]


def test_the_timed_query_is_the_star_it_claims_to_be() -> None:
    with duckdb.connect() as connection:
        sql = star_query(connection, 4)
        found = connection.execute(sql).fetchall()[0][0]
    expected = sum(
        all((i * (key + 7)) % (10 * key) < 5 * key + 3 for key in (1, 2, 3)) for i in range(1000)
    )
    assert found == expected > 0
    records = time_planning((4,), repeats=2)
    assert [record["step"] for record in records] == [DUCKDB_STEP, DP_STEP]
    assert all(0 < r["fastest_ms"] <= r["median_ms"] <= r["slowest_ms"] for r in records)


def test_the_chart_draws(tmp_path: Path) -> None:
    draw(tmp_path / "chart.png")
    assert (tmp_path / "chart.png").stat().st_size > 10_000


# --- The note -----------------------------------------------------------------------------------

NOTE = ROOT / "experiments/query-optimiser/notes/qaoa-join-order.md"
FAST, SLOW = SHOWN


def percent(value: str) -> str:
    """Two significant digits, as the note writes them."""
    number = 100 * float(value)
    if 99.5 <= number < 100:
        return "over 99%"
    return f"{number:.0f}%" if number >= 9.95 else f"{number:.2g}%"


def milliseconds(value: float) -> str:
    """Three significant digits, in seconds once there is at least one."""
    return f"{value / 1000:,.3g} s" if value >= 1000 else f"{value:.3g} ms"


def waiting(seconds: float) -> str:
    """The angle search, in the largest unit that fits."""
    for size, unit in ((86400, "days"), (3600, "hours"), (60, "minutes")):
        if seconds >= size:
            return f"{seconds / size:,.2g} {unit}"
    return f"{seconds:.2g} seconds"


def note_tables() -> dict[str, list[str]]:
    """The rows of every table in the note, written out from the committed files."""
    outcomes, timed, costs = read(OUTCOMES), read(BREAK_EVEN), read(COSTS)

    def result(name: str, method: str, depth: str = "") -> dict[str, str]:
        goals = ("", AVERAGE)
        return next(
            row
            for row in outcomes
            if (row["query"], row["method"], row["depth"]) == (name, method, depth)
            and row["score"] in ("", "log")
            and row["tuned_for"] in goals
        )

    tables: dict[str, list[str]] = {"one": [], "ten": [], "measured": [], "time": [], "depths": []}
    for name, query in QUERIES.items():
        ways = [
            result(name, "random yes/no choices"),
            result(name, "random valid order"),
            result(name, "QAOA", "1"),
            result(name, "QAOA", "5"),
        ]
        start = f"| {name} | {len(query.tables)} | "
        chances = " | ".join(percent(way["chance_of_best_order"]) for way in ways)
        tables["one"].append(f"{start}{chances} |")
        ratios = [way["best_of_10_median_cost_ratio"] for way in ways]
        cells = [
            f"{percent(way['best_of_10_is_best_order'])}, "
            + (ratio if ratio == "no order" else f"{float(ratio):.3g}×")
            for way, ratio in zip(ways, ratios, strict=True)
        ]
        tables["ten"].append(f"{start}{' | '.join(cells)} |")
        last = ways[-1]
        tables["measured"].append(
            f"{start}{int(last['runs']):,} | {int(last['runs_valid_order']):,} | "
            f"{percent(last['chance_of_valid_order'])} | {last['runs_best_order']} | "
            f"{percent(last['chance_of_best_order'])} |"
        )
    for depth in DEPTHS:
        cells = [
            f"{percent(row['chance_of_valid_order'])} / {percent(row['chance_of_best_order'])}"
            for name in QUERIES
            for row in [result(name, "QAOA", str(depth))]
        ]
        tables["depths"].append(f"| {depth} | {' | '.join(cells)} |")
    for tables_joined in TIMED_TABLES:
        fast, slow = (
            next(
                row
                for row in timed
                if (int(row["tables"]), row["depth"], row["profile"])
                == (tables_joined, "1", profile)
            )
            for profile in (FAST, SLOW)
        )
        work = next(
            row
            for row in costs
            if (int(row["tables"]), row["depth"], row["profile"]) == (tables_joined, "1", FAST)
        )
        both = ("", "_if_parallel")
        needed = [fast[f"chance_needed_to_match_exact_search{one}"] for one in both]
        odds = [one if one == "impossible" else percent(one) for one in needed]
        search = [waiting(float(fast[f"angle_search_seconds{one}"])) for one in both]
        columns = [
            str(tables_joined),
            work["logical_qubits"],
            milliseconds(float(fast["ms_per_run"])),
            milliseconds(float(fast["ms_per_run_if_parallel"])),
            milliseconds(float(slow["ms_per_run"])),
            milliseconds(float(fast["exact_search_ms"])),
            milliseconds(float(fast["duckdb_ms"])),
            " / ".join(fast[f"runs_in_exact_search_time{one}"] for one in both),
            " / ".join(odds),
            " / ".join(search),
        ]
        tables["time"].append(f"| {' | '.join(columns)} |")
    return tables


@pytest.mark.parametrize("name", ["one", "ten", "measured", "depths", "time"])
def test_the_tables_in_the_note_match_the_results(name: str) -> None:
    note = NOTE.read_text(encoding="utf-8")
    assert "\n".join(note_tables()[name]) in note


def test_the_numbers_in_the_text_of_the_note_match_the_results() -> None:
    note = " ".join(NOTE.read_text(encoding="utf-8").split())
    results = {
        (row["query"], row["method"], row["score"], row["tuned_for"], row["depth"]): row
        for row in read(OUTCOMES)
    }
    q2, q3, q10, q11, q21 = (
        {
            "log": results[name, "QAOA", "log", AVERAGE, "5"],
            "c_out": results.get((name, "QAOA", "c_out", AVERAGE, "5"), {}),
            "answer": results.get((name, "QAOA", "log", BEST_ORDER, "5"), {}),
            "valid": results[name, "random valid order", "", "", ""],
        }
        for name in ("Q2", "Q3", "Q10", "Q11", "Q21")
    )

    def exactly(row: dict[str, str], column: str = "chance_of_best_order") -> str:
        """Two significant digits, keeping a final zero."""
        value = 100 * float(row[column])
        return f"{value:.0f}%" if value >= 9.95 else f"{value:.{1 if value >= 0.995 else 2}f}%"

    share, runs = "best_order_share_of_valid", "samples_for_99_percent"
    timed = {(row["tables"], row["depth"], row["profile"]): row for row in read(BREAK_EVEN)}
    work = {
        (row["tables"], row["depth"], row["profile"], row["error_budget"]): row
        for row in read(COSTS)
    }
    large, deep = timed["18", "1", FAST], timed["18", "5", FAST]
    quickest = timed["18", "1", "qubit_maj_ns_e6/floquet_code"]
    assert float(quickest["ms_per_run"]) == min(
        float(row["ms_per_run"]) for (tables, _, _), row in timed.items() if tables == "18"
    )
    ten = [
        1000 * float(work["10", "1", FAST, b]["runtime_seconds"]) for b in ("0.1", "0.01", "0.001")
    ]
    big = work["18", "1", FAST, "0.01"]
    rotations, rounds = int(big["rotations"]), int(big["rotation_depth"])
    t_gates = big["t_gates_per_rotation"]
    step = 1e6 * float(big["runtime_seconds"]) / int(big["steps"])
    first = results["Q10", "QAOA", "log", AVERAGE, "1"], results["Q2", "QAOA", "log", AVERAGE, "1"]
    for phrase in (
        f"was {exactly(q10['log'], share)} for Q10 and {exactly(q21['log'], share)} for Q21",
        f"A random valid order scores {exactly(q10['valid'], share)}. For Q2 the figures "
        f"were {exactly(q2['log'], share)} and {exactly(q2['valid'], share)}",
        f"needs {q10['log'][runs]} runs for Q10 and {q2['log'][runs]} for Q2",
        f"Random valid orders need {q10['valid'][runs]} and {q2['valid'][runs]}",
        f"came up {percent(q11['c_out']['chance_of_best_order'])} of the time for Q11, "
        f"but {exactly(q10['c_out'])} for Q10 and {exactly(q21['c_out'])} for Q21",
        f"five layers reach {exactly(q10['answer'])} for Q10 and {exactly(q21['answer'])} for Q21",
        f"about {int(large['angle_search_runs']) // 1000} averages with one layer and "
        f"{int(deep['angle_search_runs']) // 1000:,} with five",
        f"{int(large['angle_search_runs']):,} and {int(deep['angle_search_runs']):,} runs",
        f"At 18 tables {large['runs_in_exact_search_time']} runs fit in its "
        f"{milliseconds(float(large['exact_search_ms']))}, or "
        f"{large['runs_in_exact_search_time_if_parallel']} on the ideal machine",
        f"need a {exactly(large, 'chance_needed_to_match_exact_search')} chance of giving the best "
        f"order, or {exactly(large, 'chance_needed_to_match_exact_search_if_parallel')} on the",
        f"one layer managed {percent(first[0]['chance_of_best_order'])} at four tables and "
        f"{percent(first[1]['chance_of_best_order'])} at five",
        f"that would take about {waiting(float(large['angle_search_seconds']))}, or "
        f"{waiting(float(large['angle_search_seconds_if_parallel']))} on the ideal machine",
        f"about {waiting(float(deep['angle_search_seconds']))}, or "
        f"{waiting(float(deep['angle_search_seconds_if_parallel']))}.",
        f"for 18 tables in {milliseconds(float(quickest['ms_per_run']))}, or "
        f"{milliseconds(float(quickest['ms_per_run_if_parallel']))} in the ideal case",
        f"take {waiting(float(quickest['angle_search_seconds_if_parallel']))} in the ideal case",
        f"one layer has {int(big['rotations']):,} rotations. At {big['t_gates_per_rotation']} T "
        f"gates each, that makes {int(big['t_count']):,}",
        f"in {rounds} rounds",
        f"{rotations:,} + {big['measurements']} + {rounds} × {t_gates} = "
        f"{int(big['steps']):,} steps of {step:.1f} microseconds",
        f"own steps are {rotations / int(big['steps']):.0%} of the time",
        f"each round takes {t_gates} + 1 steps",
        f"That is {big['steps_if_parallel']} steps, or "
        f"{1000 * float(big['runtime_seconds_if_parallel']):.2f} ms",
        f"about {int(big['t_count']) / int(big['steps_if_parallel']):.0f} T gates in every step, "
        f"against {int(big['t_count']) / int(big['steps']):.0f} for",
        f"from {ten[1]:.2f} ms to {ten[0]:.2f} ms, and allowing 0.1% raises it to {ten[2]:.2f} ms",
        f"{big['logical_qubits']} qubits in the program but {int(big['physical_qubits']):,}",
        f"{exactly(q2['log'], 'chance_of_lowest_score')} at five layers, against "
        f"{exactly(q2['valid'], 'chance_of_lowest_score')} for a random valid order",
    ):
        assert phrase in note, phrase

    # The claims in words.
    for better, worse in ((q3["log"], q3["valid"]), (q11["log"], q11["valid"])):
        assert float(better["chance_of_best_order"]) > float(worse["chance_of_best_order"])
    for query in (q10, q21):  # about the same as guessing
        guess = float(query["valid"]["chance_of_best_order"])
        for way in ("log", "c_out"):
            assert 0.8 * guess < float(query[way]["chance_of_best_order"]) < 1.2 * guess
        assert float(query["answer"]["chance_of_best_order"]) > 1.3 * guess
    ratio = float(q2["log"]["chance_of_best_order"]) / float(q2["valid"]["chance_of_best_order"])
    assert 0.4 < ratio < 0.6  # about half as well

    def fits(profile: str, suffix: str) -> dict[str, int]:
        return {
            row["tables"]: int(row[f"runs_in_duckdb_time{suffix}"])
            for (_, depth, name), row in timed.items()
            if (depth, name) == ("1", profile) and int(row[f"runs_in_duckdb_time{suffix}"])
        }

    assert fits(FAST, "") == {"10": 1}
    assert fits(FAST, "_if_parallel") == {"6": 1, "8": 2, "10": 7, "16": 1, "18": 1}
    for suffix, most in (("", 5), ("_if_parallel", 22)):
        assert fits(quickest["profile"], suffix)["10"] == most
        assert max(int(row[f"runs_in_duckdb_time{suffix}"]) for row in timed.values()) == most
    for row in timed.values():
        slowest_rival = max(float(row["duckdb_ms"]), float(row["exact_search_ms"]))
        assert 1000 * float(row["angle_search_seconds_if_parallel"]) > slowest_rival
    for row in results.values():
        assert int(row["duckdb_plan_cost"]) <= int(row["best_left_deep_cost"])
