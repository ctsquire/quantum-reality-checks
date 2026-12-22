# Can QAOA choose a join order? About as well as picking at random

We ran a well-known quantum method, QAOA, on five small join-order problems. With three tables it
found the best order more often than picking a valid order at random. With four tables it did about
as well as random picking, and with five about half as well. It also needs settings that take many
runs to find. We worked out how long that would take on a future quantum computer. Even on our most
generous assumptions it took longer than ordinary planning at every size we tried, up to 18 tables.
No speed-up was found, and none has been proven for QAOA on this kind of problem.

![Left: chance that one sample is the best order. QAOA beats random valid orders for three tables,
is about level for four and is behind for five. Right: time for one QAOA run against ordinary
planning, for 4 to 18 tables.](../results/qaoa.png)

[Results](../results/qaoa-results.csv) · [Angles](../results/qaoa-angles.csv) ·
[Hardware costs](../results/qaoa-costs.csv) · [Planning times](../results/qaoa-timings.csv) ·
[Break-even](../results/qaoa-break-even.csv) ·
[GitHub Actions run that found the angles and timed the planners](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51100173266) ·
[Runs that rebuild every other file and check it](https://github.com/ctsquire/quantum-reality-checks/actions/workflows/qaoa.yml)

## The method in brief

[The previous note](join-order-qubo.md) turns "which table do we join next?" into yes/no choices
with a score to minimise. Each choice needs one **qubit**, a quantum bit. A **valid order** is a set
of choices that obeys the rules, such as "each join adds exactly one table".

**QAOA** (the Quantum Approximate Optimisation Algorithm, [Farhi, Goldstone & Gutmann,
2014](https://arxiv.org/abs/1411.4028)) starts with every set of choices at once. It then repeats
two steps. The first marks each answer according to its score. The second lets answers flow into
each other. Done well, good answers become more likely to be measured. One repeat of both steps is
a **layer**. Each layer has two settings, called **angles**, which an ordinary computer has to
find by trial and error. One **run** of the circuit gives one answer.

QAOA is a rule of thumb. It does not promise the best answer, or even a valid one.

## How often did it find the best order?

The five queries are the TPC-H ones from the previous note with three to five tables. "Best" means
the best **left-deep** order: start with two tables, then add one at a time. The score is the `log`
one from that note.

The fair comparison is with **guessing**, because there are few orders to choose from: 3 for three
tables, 12 for four and 60 for five. (Swapping the first two tables changes nothing, so each order
is counted once.) There are two ways to guess. Random choices set every qubit by a coin toss, which
rarely gives a valid order. Random valid orders are just as easy to make on an ordinary computer:
shuffle the tables.

**Chance that one try gives the best order**

| Query | Tables | Random choices | Random valid order | QAOA, 1 layer | QAOA, 5 layers |
|---|---|---|---|---|---|
| Q3 | 3 | 12% | 33% | 31% | 55% |
| Q11 | 3 | 12% | 33% | 25% | 94% |
| Q10 | 4 | 0.39% | 8.3% | 2% | 7.6% |
| Q21 | 4 | 0.39% | 8.3% | 2.1% | 7.6% |
| Q2 | 5 | 0.0031% | 1.7% | 0.066% | 0.83% |

**Ten tries, keeping the cheapest.** Each cell gives the chance that the best order is among the
ten, then the typical (median) cost of the cheapest, as a multiple of the best cost. "No order"
means that usually none of the ten was valid.

| Query | Tables | Random choices | Random valid order | QAOA, 1 layer | QAOA, 5 layers |
|---|---|---|---|---|---|
| Q3 | 3 | 74%, 1× | 98%, 1× | 98%, 1× | over 99%, 1× |
| Q11 | 3 | 74%, 1× | 98%, 1× | 94%, 1× | 100%, 1× |
| Q10 | 4 | 3.8%, no order | 58%, 1× | 19%, 1.45× | 54%, 1× |
| Q21 | 4 | 3.8%, no order | 58%, 1× | 19%, 16.4× | 54%, 1× |
| Q2 | 5 | 0.031%, no order | 15%, 2.4× | 0.66%, no order | 8%, 3.16× |

Exact search finds the best left-deep order every time. DuckDB's own plan was as good or better for
all five queries.

With four and five tables, most of what QAOA learned was how to obey the rules, not which order is
cheap. Of its valid answers at five layers, the share that were the best order was 9.0% for Q10 and
9.2% for Q21. A random valid order scores 8.3%. For Q2 the figures were 1.8% and 1.7%.

To be 99% sure of seeing the best order, five-layer QAOA needs 59 runs for Q10 and 555 for Q2.
Random valid orders need 53 and 275.

### Do more layers help?

Mostly. The angles aim for a low average score. That is not quite the same as a high chance of a
valid order, or of the best one, so a chance can dip even as the average improves. Each cell shows
the chance of any valid order, then of the best order.

| Layers | Q3 | Q11 | Q10 | Q21 | Q2 |
|---|---|---|---|---|---|
| 1 | 74% / 31% | 72% / 25% | 24% / 2% | 24% / 2.1% | 3.9% / 0.066% |
| 2 | 96% / 47% | 96% / 38% | 53% / 4.5% | 53% / 4.5% | 9.2% / 0.16% |
| 3 | over 99% / 51% | 98% / 78% | 74% / 5.8% | 60% / 5.2% | 21% / 0.35% |
| 4 | over 99% / 51% | 99% / 91% | 70% / 6.2% | 71% / 6.3% | 33% / 0.58% |
| 5 | over 99% / 55% | 99% / 94% | 84% / 7.6% | 82% / 7.6% | 47% / 0.83% |

### What the Q# circuit measured

The chances above are worked out exactly, from a fast copy of the circuit in NumPy that the tests
check against Q#. The Q# circuit was then run with the same angles. At five layers:

| Query | Tables | Runs | Valid orders | Expected | Best orders | Expected |
|---|---|---|---|---|---|---|
| Q3 | 3 | 1,000 | 1,000 | over 99% | 555 | 55% |
| Q11 | 3 | 1,000 | 996 | 99% | 946 | 94% |
| Q10 | 4 | 1,000 | 836 | 84% | 69 | 7.6% |
| Q21 | 4 | 1,000 | 824 | 82% | 70 | 7.6% |
| Q2 | 5 | 200 | 94 | 47% | 1 | 0.83% |

### Two other settings

- **The exact cost, `c_out`.** At five layers the best order came up over 99% of the time for Q11,
  but 8.4% for Q10 and 7.0% for Q21. With four tables that is again about the same as a random
  valid order.
- **Angles tuned with the answer in hand.** Normally the angles aim for a low average score. If they
  aim straight at the best order, five layers reach 12% for Q10 and 31% for Q21, which clearly beats
  random picking. Nobody could do this in practice, because it needs the answer first. It does show
  that the circuit can do better than the usual way of tuning it.

## Finding the angles is the expensive part

The search starts from some angles and walks downhill. At each step it needs the average score at
the current angles, and at slightly changed ones to see which way is down. On a real quantum
computer each average means running the circuit many times. We assume 1,000 runs. For Q2, one walk
took about 37 averages with one layer and 516 with five. That is 37,000 and 516,000 runs, to improve
on an answer that takes at most a few hundred random tries.

That count is generous. It covers one walk, and any one walk can end up somewhere poor. We made 200
for each setting with three or four tables and 40 with five. Our averages were also exact, so tiny
changes to the angles were enough to see the slope. With 1,000 runs the noise would hide such small
changes, and a real search would need more runs. On the other hand, angles are sometimes reused
between similar problems, which would save most of this cost. That was not tested.

Half the walks began from a ramp, where the first angle grows from layer to layer and the second
shrinks. Good angles often have this shape. The other half began anywhere. One more walk began from
the best angles for one layer less, stretched to fit ([Zhou et al.,
2020](https://arxiv.org/abs/1812.01041)).

## What would larger problems cost?

Beyond five tables we did not simulate the circuit, so **its chance of success is unknown**. What can
be worked out is the time for one run, and from that, how good each run would have to be.

The table is for one layer, the cheapest useful circuit. "Fast" and "slow" are the quickest and
slowest of the shared hardware profiles with ordinary gates (`qubit_gate_ns_e4` and
`qubit_gate_us_e3`, both with the surface code). "Ideal" is the fast one with every rotation that
could run side by side doing so, ignoring the extra hardware that needs. The next section explains
why it is so much quicker. In the last three columns, the first figure is for the fast machine and
the second for the ideal one. "Impossible" means that not even one run fits.

| Tables | Qubits | One run, fast | One run, ideal | One run, slow | Exact search | DuckDB | Runs that fit in the exact search's time | Chance each run would need | Finding the angles |
|---|---|---|---|---|---|---|---|---|---|
| 4 | 8 | 0.224 ms | 0.158 ms | 605 ms | 0.022 ms | 0.0954 ms | 0 / 0 | impossible / impossible | 8.3 seconds / 5.8 seconds |
| 6 | 24 | 0.534 ms | 0.254 ms | 1.76 s | 0.103 ms | 0.3 ms | 0 / 0 | impossible / impossible | 20 seconds / 9.4 seconds |
| 8 | 48 | 1.01 ms | 0.332 ms | 3.34 s | 0.344 ms | 0.86 ms | 0 / 1 | impossible / 99% | 37 seconds / 12 seconds |
| 10 | 80 | 2.42 ms | 0.585 ms | 6.75 s | 1.87 ms | 4.23 ms | 0 / 3 | impossible / 78% | 1.5 minutes / 22 seconds |
| 12 | 120 | 3.79 ms | 0.675 ms | 10.6 s | 9.23 ms | 0.445 ms | 2 / 13 | 90% / 30% | 2.3 minutes / 25 seconds |
| 14 | 168 | 5.61 ms | 0.764 ms | 15.6 s | 42.9 ms | 0.667 ms | 7 / 56 | 48% / 7.9% | 3.5 minutes / 28 seconds |
| 16 | 224 | 8.02 ms | 0.907 ms | 25.8 s | 198 ms | 0.959 ms | 24 / 217 | 17% / 2.1% | 4.9 minutes / 34 seconds |
| 18 | 288 | 11 ms | 1 ms | 35.3 s | 986 ms | 1.33 ms | 89 / 983 | 5% / 0.47% | 6.8 minutes / 37 seconds |

- **DuckDB leaves room for very few runs.** On the fast machine one run fits in DuckDB's time at ten
  tables, and none at the other sizes. On the ideal one it is seven runs at ten tables, two at eight,
  one at 6, 16 and 18, and none at the rest. A single run would have to be right 99% of the time.
  DuckDB is quicker at 12 tables than at 10 because from 12 tables it stops looking for the
  best plan and [switches to a quick
  approximation](https://github.com/duckdb/duckdb/blob/v1.5.6/src/include/duckdb/optimizer/join_order/plan_enumerator.hpp).
- **Exact search leaves an opening, on paper.** It slows down sharply. At 18 tables 89 runs fit in
  its 986 ms, or 983 on the ideal machine. For 99% confidence overall, each run would need a 5.0%
  chance of giving the best order, or 0.47% on the ideal machine. In our tests one layer managed 2%
  at four tables and 0.066% at five. The chance fell as tables were added. How far it would fall by
  18 tables is not known.
- **Finding the angles closes it.** At 18 tables that would take about 6.8 minutes, or 37 seconds on
  the ideal machine, even if it needs no more averages than it did at five. With five layers it
  would take about 9.6 hours, or 59 minutes. This is the largest cost at every size.
- The quickest profile of all is a Majorana qubit that has not been built at scale. It runs one layer
  for 18 tables in 3.53 ms, or 0.322 ms in the ideal case. In DuckDB's time it fits at most 5 runs,
  or 22 in the ideal case, both at ten tables. Finding the angles for 18 tables would still take 12
  seconds in the ideal case, against 986 ms for the whole exact search.
- The exact search is plain Python. A compiled version would be faster, leaving room for fewer runs.

### How the work was counted

- The QDK counted the work of the real Q# circuit at every size shown. It then sized the hardware
  with the project's shared estimator.
- Almost all the work is **rotations**: turning a qubit by a chosen angle. An error-corrected machine
  builds each one from many simple steps called T gates. At 18 tables, one layer has 3,294
  rotations. At 16 T gates each, that makes 52,704.
- The circuit is laid out so that rotations on different qubits can happen side by side, in 21 rounds.
  The estimator only gives part credit for this. Rotations in one round share their T-gate steps,
  but each rotation is also charged one step of its own, one after another, and so is each
  measurement. That makes 3,294 + 288 + 21 × 16 = 3,918 steps of 2.8 microseconds. The rotations'
  own steps are 84% of the time.
- The ideal case removes that charge: each round takes 16 + 1 steps, and one more step measures every
  qubit. That is 358 steps, or 1.00 ms. It is a lower limit, not a design. It would have to deliver
  about 147 T gates in every step, against 13 for the machine we costed, and we have not
  costed the extra qubits.
- Each run is allowed a 1% chance of failing through hardware errors. At ten tables, allowing 10%
  cuts the fast time from 2.42 ms to 1.68 ms, and allowing 0.1% raises it to 2.46 ms.
- The fast machine for 18 tables needs 288 qubits in the program but 406,210 physical ones, because
  of error correction.

## What this does and doesn't show

- Five small queries, up to five tables and five layers. Deeper circuits, other mixing steps that
  keep every answer valid, or better encodings might do better. None was tried.
- Q2's `log` score prefers an order that costs 3.2 times the best left-deep one. So even a perfect
  optimiser would miss "best" there. Judged on the order the score does prefer, QAOA did no better:
  0.87% at five layers, against 1.7% for a random valid order.
- The angle search can miss better angles. Going on from the recorded angles improved the average
  score by less than 0.5% of the lowest possible score. A much wider search, not in the results
  files, did find slightly better angles for every query, but the conclusions stayed the same.
- Simulating noise-free circuits flatters QAOA. Real hardware adds errors.
- Simulation stops at five tables (15 qubits). Six tables need 24 qubits: about 16.8 million numbers,
  updated for every step of the search.
- The planning times are for made-up star-shaped queries, where one central table links to all the
  others. This shape is hard for exact search. DuckDB's time includes working out its row estimates.
  All times are the middle of five runs on a four-core GitHub machine.
- Several quantum computers could share the runs. That would divide the times above, and the
  same is true of ordinary computers.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/qaoa_join_order.py timings --output my-results
python scripts/qaoa_join_order.py angles --output my-results  # about a quarter of an hour
python scripts/qaoa_join_order.py results
python scripts/qaoa_join_order.py costs
python scripts/qaoa_join_order.py compare
python -m pytest tests/test_qaoa.py -v -rA
```

The first two can give slightly different numbers on another machine. The other three rebuild the
committed files exactly from the recorded angles and times, and the **QAOA** workflow checks that
they do.
