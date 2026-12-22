"""Look for a join order with QAOA, the Quantum Approximate Optimisation Algorithm.

QAOA starts with every possible answer at once and alternates two steps. The **cost layer** turns
each answer by an amount that depends on its score, and the **mixer** lets answers flow into each
other. With well-chosen angles, answers with low scores become more likely to be measured. An
ordinary computer has to find those angles. Farhi, Goldstone & Gutmann (2014),
https://arxiv.org/abs/1411.4028.

The circuit is Q# (``quantum/query-optimiser``) and every reported sample is measured from it.
``Problem.state`` is a fast copy of the same circuit in NumPy, used only to search for angles and to
work out exact chances. The tests check that the two agree.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any, TypeAlias

import numpy as np
import numpy.typing as npt
from qdk import Context
from scipy.optimize import minimize

from reality_checks.query_optimiser.qubo import Floats, Qubo
from reality_checks.shared.resource_estimates import LogicalCost

Bits: TypeAlias = npt.NDArray[np.int64]


def pair_rounds(tables: int) -> list[list[tuple[int, int]]]:
    """Every pair of choices the join-order score can link, in rounds that share no qubit.

    Pairs in one round can be rotated at the same time. Inside a join every two tables are linked,
    which is a round-robin tournament: ``tables - 1`` rounds, or ``tables`` if that is odd. Each
    table is also linked to itself in the next join, which adds two more rounds, or fewer if there
    are fewer than three joins with choices.
    """
    joins = range(tables - 2)
    seats = tables + tables % 2  # an odd number of tables leaves one idle in every round
    rounds = []
    for turn in range(seats - 1):
        circle = [0, *((turn + seat) % (seats - 1) + 1 for seat in range(seats - 1))]
        meetings = zip(circle[: seats // 2], reversed(circle[seats // 2 :]), strict=True)
        present = [(min(pair), max(pair)) for pair in meetings if max(pair) < tables]
        rounds.append(
            [(join * tables + a, join * tables + b) for join in joins for a, b in present]
        )
    for parity in (0, 1):
        between = [
            (join * tables + table, (join + 1) * tables + table)
            for join in joins[parity:-1:2]
            for table in range(tables)
        ]
        if between:
            rounds.append(between)
    return rounds


@dataclass(frozen=True)
class Problem:
    """A QUBO as the circuit needs it: the ±1 form, divided by the penalty.

    Dividing the score by a fixed number does not change which answer is best. It makes gamma
    comparable between problems: breaking one rule always costs 1, so angles from 0 to 2π cover a
    whole turn.
    """

    tables: int
    fields: tuple[float, ...]
    pairs: tuple[tuple[int, int], ...]
    couplings: tuple[float, ...]
    energies: Floats | None  # of every answer, without the constant; None if there are too many

    @classmethod
    def from_qubo(cls, qubo: Qubo, tables: int, *, simulate: bool = True) -> Problem:
        """Read off the angles' weights. ``simulate=False`` skips listing every answer."""
        ising = qubo.to_ising()
        pairs = [pair for one in pair_rounds(tables) for pair in one]
        couplings = [float(ising.couplings[pair]) / qubo.penalty for pair in pairs]
        if np.count_nonzero(ising.couplings) > np.count_nonzero(couplings):
            raise ValueError("The score links choices that the circuit does not.")
        kept = [(pair, weight) for pair, weight in zip(pairs, couplings, strict=True) if weight]
        energies = (qubo.every_energy() - ising.constant) / qubo.penalty if simulate else None
        return cls(
            tables,
            tuple(float(field) / qubo.penalty for field in ising.fields),
            tuple(pair for pair, _ in kept),
            tuple(weight for _, weight in kept),
            energies,
        )

    @property
    def qubits(self) -> int:
        """One per choice."""
        return len(self.fields)

    @cached_property
    def _flips(self) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64]]:
        """How many choices differ between any two settings of the low, and high, half."""
        half = self.qubits // 2
        low, high = (
            np.array([[(a ^ b).bit_count() for a in range(1 << n)] for b in range(1 << n)])
            for n in (half, self.qubits - half)
        )
        return low, high

    def state(self, angles: Sequence[float] | Floats) -> npt.NDArray[np.complex128]:
        """The amplitude of every answer after the circuit. Bit i of the position is choice i.

        ``angles`` lists every gamma, then every beta.
        """
        if self.energies is None:
            raise ValueError("This problem was made without simulation.")
        gammas, betas = np.split(np.asarray(angles, dtype=float), 2)
        low, high = self._flips
        half = len(low).bit_length() - 1
        state = np.full((len(high), len(low)), 2 ** (-self.qubits / 2), dtype=np.complex128)
        energies = self.energies.reshape(state.shape)
        for gamma, beta in zip(gammas, betas, strict=True):
            state *= np.exp(-1j * gamma * energies)
            # e^(-iβX) keeps a qubit with weight cos β and flips it with weight -i·sin β.
            stay, flip = math.cos(beta), -1j * math.sin(beta)
            for_low = np.array([stay ** (half - d) * flip**d for d in range(half + 1)])
            rest = self.qubits - half
            for_high = np.array([stay ** (rest - d) * flip**d for d in range(rest + 1)])
            state = for_high[high] @ state @ for_low[low]
        return state.reshape(-1)

    def chances(self, angles: Sequence[float] | Floats) -> Floats:
        """The chance of measuring each answer."""
        return np.asarray(np.abs(self.state(angles)) ** 2, dtype=np.float64)

    def mean_energy(self, angles: Sequence[float] | Floats) -> float:
        """The average score of a measured answer, in penalties, leaving out the constant."""
        assert self.energies is not None
        return float(self.chances(angles) @ self.energies)


@dataclass(frozen=True)
class AngleSearch:
    """The best angles found, and how often the search had to ask for a value to improve."""

    angles: tuple[float, ...]  # every gamma, then every beta
    evaluations: int
    starts: int


def improve(
    problem: Problem, start: Sequence[float] | Floats, target: int | None = None
) -> tuple[float, Floats, int]:
    """Walk downhill from one starting point. Returns the value, the angles and the evaluations.

    The value is the average score. If ``target`` is given, it is instead the chance of *not*
    measuring that one answer.
    BFGS estimates each slope by changing one angle at a time, and those extra values are counted.
    A quantum computer would need the circuit run many times for every one of them.
    """

    def value(angles: Floats) -> float:
        if target is None:
            return problem.mean_energy(angles)
        return 1 - float(problem.chances(angles)[target])

    result = minimize(value, start, method="BFGS", options={"maxiter": 300, "gtol": 1e-4})
    return float(result.fun), np.asarray(result.x, dtype=np.float64), int(result.nfev)


def stretch(angles: Sequence[float]) -> Floats:
    """Turn good angles for one circuit into a starting point with one more layer.

    Read each list of angles as a curve over the layers and draw the same curve with one more point.
    This is INTERP in Zhou et al. (2020), https://arxiv.org/abs/1812.01041.
    """
    depth = len(angles) // 2
    earlier = np.arange(depth + 1) / depth
    return np.concatenate(
        [
            earlier * np.append(0, part) + (1 - earlier) * np.append(part, 0)
            for part in np.split(np.array(angles), 2)
        ]
    )


def starting_points(
    depth: int, starts: int, seed: int, shallower: AngleSearch | None = None
) -> list[Floats]:
    """``starts`` random points, plus the stretched angles of a circuit with one layer less.

    Every second point is a ramp: the gammas rise from layer to layer while the betas shrink
    towards zero. Good angles usually have this shape. The rest may fall anywhere in a whole turn.
    """
    random = np.random.default_rng([seed, depth])
    middles = (np.arange(depth) + 0.5) / depth
    points = []
    for index in range(starts):
        if index % 2:
            points.append(random.random(2 * depth) * np.repeat([2 * np.pi, np.pi], depth))
        else:
            gamma, beta = random.uniform([0.1, 0.2], [1.5, 0.9])
            points.append(np.concatenate([gamma * middles, -beta * (1 - middles)]))
    return points if shallower is None else [*points, stretch(shallower.angles)]


def search_angles(
    problem: Problem,
    depth: int,
    starts: int,
    seed: int,
    shallower: AngleSearch | None = None,
    target: int | None = None,
) -> AngleSearch:
    """Walk downhill from every one of ``starting_points``, and keep the best.

    See ``improve`` for ``target``.
    """
    points = starting_points(depth, starts, seed, shallower)
    found = [improve(problem, point, target) for point in points]
    best = min(found, key=lambda one: one[0])[1]
    # Half a turn more or less of beta changes nothing that can be measured.
    best[depth:] = (best[depth:] + np.pi / 2) % np.pi - np.pi / 2
    # Rounded so that the angles written to a file are exactly the angles used.
    angles = tuple(round(float(angle), 6) for angle in best)
    return AngleSearch(angles, sum(evaluations for _, _, evaluations in found), len(points))


@dataclass(frozen=True)
class BestOf:
    """What to expect from taking several samples and keeping the cheapest valid order."""

    chance_of_best: float
    chance_of_nothing: float  # no sample was a valid order
    median_cost: float | None  # None if at least half of all attempts find no valid order


def best_of(chances: Sequence[float] | Floats, costs: Sequence[float], samples: int) -> BestOf:
    """Work out exactly what the cheapest of ``samples`` independent answers looks like.

    ``chances`` and ``costs`` cover every valid order. Whatever chance is left over belongs to
    answers that are not an order.
    """
    ranked = sorted(zip(costs, chances, strict=True))
    lowest = ranked[0][0] * (1 + 1e-9)  # orders that tie for the lowest cost all count as best
    reached = np.cumsum([chance for _, chance in ranked])
    # The cheapest sample costs at most c unless every sample missed all orders costing c or less.
    achieved = 1 - (1 - np.minimum(reached, 1)) ** samples
    ties = sum(cost <= lowest for cost, _ in ranked)
    median = next((cost for (cost, _), a in zip(ranked, achieved, strict=True) if a > 0.5), None)
    return BestOf(float(achieved[ties - 1]), float(1 - achieved[-1]), median)


def runs_for_certainty(chance: float, certainty: float = 0.99) -> float:
    """Samples needed before the answer has turned up with probability ``certainty``."""
    return max(1.0, math.log1p(-certainty) / math.log1p(-chance)) if chance < 1 else 1.0


def chance_needed(runs: float, certainty: float = 0.99) -> float | None:
    """The least chance per run that finds the answer within ``runs`` runs, or None if below one."""
    whole = math.floor(runs)
    return -math.expm1(math.log1p(-certainty) / whole) if whole >= 1 else None


def _arguments(problem: Problem, angles: Sequence[float]) -> tuple[Any, ...]:
    depth = len(angles) // 2
    return (
        list(angles[:depth]),
        list(angles[depth:]),
        list(problem.fields),
        list(problem.pairs),
        list(problem.couplings),
    )


def sample(
    context: Context, problem: Problem, angles: Sequence[float], shots: int, seed: int
) -> Bits:
    """Run the Q# circuit ``shots`` times. Each row is one measured answer."""
    circuit = context.code.RealityChecks.QueryOptimiser.SampleQaoa
    results = context.run(circuit, shots, *_arguments(problem, angles), seed=seed)
    return np.array([[int(str(bit) == "One") for bit in shot] for shot in results])


def circuit_cost(context: Context, problem: Problem, depth: int) -> LogicalCost:
    """Count the work of running the circuit once. The angles do not affect the count."""
    circuit = context.code.RealityChecks.QueryOptimiser.SampleQaoa
    angles = [0.1234 + 0.01 * index for index in range(2 * depth)]
    return LogicalCost.from_counts(context.logical_counts(circuit, *_arguments(problem, angles)))
