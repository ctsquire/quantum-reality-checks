# Can QAOA choose a join order? Not better than picking at random

We ran a well-known quantum method, QAOA, on five small join-order problems. With three tables it
found the best order more often than picking a valid order at random. With four and five tables it
did worse than random picking. For larger problems we worked out how long a future quantum computer
would take. In the time DuckDB needs to finish the whole job, there is room for four runs at most,
and usually for none. No speed-up was found, and none has been proven for QAOA on this kind of
problem.

![Left: chance that one sample is the best order. QAOA beats random valid orders for three tables
and loses for four and five. Right: time for one QAOA run against ordinary planning, for 4 to 18
tables.](../results/qaoa.png)

[Results](../results/qaoa-results.csv) · [Angles](../results/qaoa-angles.csv) ·
[Hardware costs](../results/qaoa-costs.csv) · [Planning times](../results/qaoa-timings.csv) ·
[Break-even](../results/qaoa-break-even.csv) ·
[GitHub Actions run that found the angles and timed the planners](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51087515862) ·
[run that rebuilt every other file](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51094354063)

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
| Q3 | 3 | 12% | 33% | 31% | 59% |
| Q11 | 3 | 12% | 33% | 25% | 76% |
| Q10 | 4 | 0.39% | 8.3% | 2% | 7% |
| Q21 | 4 | 0.39% | 8.3% | 2.1% | 6.9% |
| Q2 | 5 | 0.0031% | 1.7% | 0.066% | 0.58% |

**Ten tries, keeping the cheapest.** Each cell gives the chance that the best order is among the
ten, then the typical (median) cost of the cheapest, as a multiple of the best cost. "No order"
means that usually none of the ten was valid.

| Query | Tables | Random choices | Random valid order | QAOA, 1 layer | QAOA, 5 layers |
|---|---|---|---|---|---|
| Q3 | 3 | 74%, 1× | 98%, 1× | 98%, 1× | over 99%, 1× |
| Q11 | 3 | 74%, 1× | 98%, 1× | 94%, 1× | over 99%, 1× |
| Q10 | 4 | 3.8%, no order | 58%, 1× | 19%, 1.45× | 51%, 1× |
| Q21 | 4 | 3.8%, no order | 58%, 1× | 19%, 16.4× | 51%, 1× |
| Q2 | 5 | 0.031%, no order | 15%, 2.4× | 0.66%, no order | 5.6%, 4.28× |

Exact search finds the best left-deep order every time. DuckDB's own plan was as good or better for
all five queries.

With four and five tables, most of what QAOA learned was how to obey the rules, not which order is
cheap. Of its valid answers at five layers, the share that were the best order was 9.1% for Q10 and 9.0% for Q21.
A random valid order scores 8.3%. For Q2 both were 1.7%.

To be 99% sure of seeing the best order, five-layer QAOA needs 64 runs for Q10 and 798 for Q2.
Random valid orders need 53 and 275.

### Do more layers help?

Mostly, and by less each time. The angles aim for a low average score, not for the best order, so
the chance of the best order can slip even as the average improves. Each cell shows the chance of
any valid order, then of the best order.

| Layers | Q3 | Q11 | Q10 | Q21 | Q2 |
|---|---|---|---|---|---|
| 1 | 74% / 31% | 72% / 25% | 24% / 2% | 24% / 2.1% | 3.9% / 0.066% |
| 2 | 98% / 33% | 98% / 34% | 43% / 3.4% | 43% / 3.3% | 9.2% / 0.16% |
| 3 | 97% / 48% | 99% / 40% | 74% / 6.5% | 65% / 5.8% | 18% / 0.3% |
| 4 | over 99% / 51% | over 99% / 73% | 70% / 6.2% | 70% / 6.4% | 33% / 0.58% |
| 5 | over 99% / 59% | over 99% / 76% | 76% / 7% | 77% / 6.9% | 33% / 0.58% |

### What the Q# circuit measured

The chances above are worked out exactly, from a fast copy of the circuit in NumPy that the tests
check against Q#. The Q# circuit was then run with the same angles. At five layers:

| Query | Tables | Runs | Valid orders | Expected | Best orders | Expected |
|---|---|---|---|---|---|---|
| Q3 | 3 | 1,000 | 999 | over 99% | 597 | 59% |
| Q11 | 3 | 1,000 | 995 | over 99% | 770 | 76% |
| Q10 | 4 | 1,000 | 738 | 76% | 61 | 7% |
| Q21 | 4 | 1,000 | 765 | 77% | 59 | 6.9% |
| Q2 | 5 | 200 | 60 | 33% | 1 | 0.58% |

### Two other settings

- **The exact cost, `c_out`.** At five layers the best order came up 99% of the time for Q11, but
  8.0% for Q10 and 6.7% for Q21. That is no better than a random valid order for four tables.
- **Angles tuned with the answer in hand.** Normally the angles aim for a low average score. If they
  aim straight at the best order, five layers reach 8.0% for Q10 and 12% for Q21. Nobody could do
  this in practice, because it needs the answer first. Even then it is about level with a
  random valid order for Q10, and a little ahead for Q21.

## Finding the angles is the expensive part

Each step of the angle search needs an average score. On a real quantum computer that means running
the circuit many times. We assume 1,000 runs per step. For Q2, one attempt took about 56 steps with
one layer and 1,779 with five. That is 56,000 and 1,779,000 runs, to improve an answer that takes
at most a few hundred random tries.

We made 20 to 31 attempts per setting, from different starting angles, because any one attempt can end
up somewhere poor. The search here used exact averages. A real one would see noisy ones and could do
worse. Angles are sometimes reused between similar problems, which would save most of this cost.
That was not tested.

## What would larger problems cost?

Beyond five tables we did not simulate the circuit, so **its chance of success is unknown**. What can
be worked out is the time for one run, and from that, how good each run would have to be.

The table is for one layer, the cheapest useful circuit. "Fast" and "slow" are the quickest and
slowest of the shared hardware profiles with ordinary gates (`qubit_gate_ns_e4` and
`qubit_gate_us_e3`, both with the surface code). The last three columns use the fast one.
"Impossible" means that not even one run fits.

| Tables | Qubits | One run, fast | One run, slow | Exact search | DuckDB | Runs that fit in the exact search's time | Chance each run would need | Finding the angles |
|---|---|---|---|---|---|---|---|---|
| 4 | 8 | 0.224 ms | 605 ms | 0.0132 ms | 0.0661 ms | 0 | impossible | 13 seconds |
| 6 | 24 | 0.534 ms | 1.76 s | 0.0569 ms | 0.18 ms | 0 | impossible | 30 seconds |
| 8 | 48 | 1.01 ms | 3.34 s | 0.284 ms | 0.727 ms | 0 | impossible | 57 seconds |
| 10 | 80 | 2.42 ms | 6.75 s | 1.53 ms | 3.51 ms | 0 | impossible | 2.3 minutes |
| 12 | 120 | 3.79 ms | 10.6 s | 7.93 ms | 0.401 ms | 2 | 90% | 3.5 minutes |
| 14 | 168 | 5.61 ms | 15.6 s | 41.8 ms | 0.573 ms | 7 | 48% | 5.2 minutes |
| 16 | 224 | 8.02 ms | 25.8 s | 203 ms | 0.803 ms | 25 | 17% | 7.5 minutes |
| 18 | 288 | 11 ms | 35.3 s | 1.12 s | 1.07 ms | 102 | 4.4% | 10 minutes |

- **DuckDB is out of reach.** One run on the fast machine takes longer than DuckDB's whole job at every
  size except ten tables. There one run fits, and it would have to be right 99% of the time.
  DuckDB is quicker at 12 tables than at 10 because from 12 tables it stops looking for the
  best plan and [switches to a quick
  approximation](https://github.com/duckdb/duckdb/blob/v1.5.6/src/include/duckdb/optimizer/join_order/plan_enumerator.hpp).
- **Exact search leaves an opening, on paper.** It slows down sharply. At 18 tables 102 runs fit in
  its 1.12 seconds. Each would need a 4.4% chance of giving the best order, for 99% confidence
  overall. In our tests one layer managed 2% at four tables and 0.066% at five. The
  chance fell as tables were added. How far it would fall by 18 tables is not known.
- **That leaves out the angles.** Finding them would take about 10 minutes at 18 tables, even if it
  needs no more steps than it did at five. With five layers it would take about 33 hours.
- The best profile of all, a Majorana qubit that has not been built at scale, runs one layer for 18
  tables in 3.53 ms. That allows 318 runs, each needing a 1.4% chance. In DuckDB's time it
  fits four runs at ten tables, one at eight and none at the other sizes.
- The exact search is plain Python. A compiled version would be faster, leaving room for fewer runs.

### How the work was counted

- The QDK counted the work of the real Q# circuit at every size shown. It then sized the hardware
  with the project's shared estimator.
- Almost all the work is **rotations**: turning a qubit by a chosen angle. An error-corrected machine
  builds each one from many simple steps called T gates. At 18 tables, one layer has 3,294
  rotations. At 16 T gates each, that makes 52,704.
- Rotations on different qubits can happen side by side. The circuit is laid out for this, so those
  3,294 rotations take only 21 rounds.
- Each run is allowed a 1% chance of failing through hardware errors. At ten tables, allowing 10%
  cuts the fast time from 2.42 ms to 1.68 ms, and allowing 0.1% raises it to 2.46 ms.
- The fast machine for 18 tables needs 288 qubits in the program but 406,210 physical ones, because
  of error correction.

## What this does and doesn't show

- Five small queries, up to five tables and five layers. Deeper circuits, other mixing steps that
  keep every answer valid, or better encodings might do better. None was tried.
- Q2's `log` score prefers an order that costs 3.2 times the best left-deep one. So even a perfect
  optimiser would miss "best" there. Judged on the order the score does prefer, QAOA did no better:
  0.60% at five layers.
- The angle search can miss better angles. Restarting it from the recorded angles
  improved the average score by less than 1% of the lowest possible score. Q2 had fewer starting
  points because each step is slow.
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
