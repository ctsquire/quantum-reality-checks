# Can a quantum optimiser choose better query plans than a real database?

## The question and the answer

To answer a question, a database often has to **join** tables: match up rows, such as customers with their orders. It
joins two at a time, and a good **join order** can save a lot of work. Could a quantum computer pick a better one?

**Not in our tests.** We tried QAOA, a well-known quantum method, on five small queries. It never beat the plan that
DuckDB, an ordinary database, had already chosen. With three tables it found the best order more often than picking a
workable order at random. With four it was about the same, and with five about half as good.

![Left: chance that one try gives the best order, for QAOA and for picking at random. Right: time for one QAOA run against ordinary planning, for 4 to 18 tables](results/qaoa.png)

*Left: higher is better. Blue circles are QAOA and dark diamonds are random picks. Right: lower is faster. The blue and
orange lines are a single quantum run. The dark lines are the whole job on an ordinary computer.*

- **It is slow to set up.** QAOA needs settings that take many runs to find. In our estimates, that alone took longer
  than ordinary planning at every size, from 4 to 18 tables, even in an ideal case.
- **There was little to gain on these queries.** DuckDB picked each order in under 0.3 milliseconds. Judged by
  how many rows it would handle, its plan was the best possible for six of the seven queries we checked, and 4% worse for
  the other.
- **No speed-up has been proven**, but this does not rule one out. Bigger queries are much harder for ordinary computers,
  and we could not simulate QAOA on those.

## Why it matters

Every order gives the same answer, but some take far more work. The number of possible orders also shoots up: 12 for
four tables, but 360 for six. So it is a natural job for quantum.

Research groups have [already explored this](#what-others-found), and the idea is not ours. We add a version in Q#,
Microsoft's quantum language, that anyone can run again. We compare it with a real database and with random picks, and
estimate its time.

## How we tested it

1. **We took queries from TPC-H**, a standard set of database test questions. [DuckDB](https://duckdb.org) gave us its
   plans and its row estimates. We checked seven queries, of 3 to 6 tables, and gave the five smallest to QAOA.
2. **We scored every order** by adding up the rows that each join is expected to produce. Fewer is better.
3. **We simulated QAOA.** We worked out its exact chance of success, then ran the Q# program to check. For query Q10,
   69 of 1,000 runs gave the best order, where 7.6% was expected.
4. **We estimated the time on future hardware** with Microsoft's resource estimator, for up to 18 tables. We timed
   ordinary planning on made-up queries of the same sizes.

**What the words mean** ([full glossary](../../GLOSSARY.md))

- The **query planner** is the part of a database that decides how to answer a query. It relies on **cardinality**, the
  number of rows each step will produce, which it has to guess.
- **Dynamic programming** finds the best order without trying each one. It works out the best way to join each small group
  of tables, then builds on those. We call this **exact search**.
- A **left-deep** plan starts with two tables and adds one table at a time.
- A **QUBO** is a problem written as yes-or-no choices with a score to make as low as possible. Here each choice is "has
  this table been joined by this point?" Sets of choices that make sense are **valid orders**.
- A **qubit** is the quantum version of a bit. Each yes-or-no choice needs one.
- **QAOA** (the [Quantum Approximate Optimisation Algorithm](https://arxiv.org/abs/1411.4028)) starts with every set of
  choices at once, then repeats a step that makes low scores more likely to be seen. Each repeat is a **layer**, and each
  **run** gives one answer.
- **Angles** are the settings for each layer. An ordinary computer finds them by trial and error, using many runs.
- A **heuristic** is a rule of thumb. QAOA is one: it does not promise the best answer, or even a valid one.

## Results

### How often did it find the best order?

"Best" means the best left-deep order. QAOA has five layers here, the most we tried.

| Query | Tables | One try: random valid order | One try: QAOA | Ten tries: random valid order | Ten tries: QAOA |
|---|---|---|---|---|---|
| Q3 | 3 | 33% | 55% | 98% | over 99% |
| Q11 | 3 | 33% | 94% | 98% | 100% |
| Q10 | 4 | 8.3% | 7.6% | 58% | 54% |
| Q21 | 4 | 8.3% | 7.6% | 58% | 54% |
| Q2 | 5 | 1.7% | 0.83% | 15% | 8% |

Random orders are the fair rival, as shuffling the tables is easy. Exact search always finds the best left-deep order.

QAOA did learn something. Setting every choice by a coin toss gives the best order only 0.39% of the time with four
tables, and 0.0031% with five. But with four or more tables, QAOA mostly learned to give valid orders, not cheap ones.

### How long would it take?

These are for one layer, the quickest version, on fast hardware. The ideal case lets more work happen side by side.

| Tables | DuckDB | Exact search | One QAOA run | Finding the angles | Finding the angles, ideal case |
|---|---|---|---|---|---|
| 4 | 0.0954 ms | 0.022 ms | 0.224 ms | 8.3 seconds | 5.8 seconds |
| 10 | 4.23 ms | 1.87 ms | 2.42 ms | 1.5 minutes | 22 seconds |
| 18 | 1.33 ms | 986 ms | 11 ms | 6.8 minutes | 37 seconds |

- **The angles are the biggest cost at every size.** We assumed 37,000 runs to find them, based on our five-table query. A
  real search would probably need more. Reusing angles from a similar query could save most of this, but is untested.
- **DuckDB is quicker at 18 tables than at 10**, as it switches to a rough shortcut from 12 tables.
- **Without the angles, there is an opening on paper.** At 18 tables, 89 runs fit in the time of the exact search. QAOA
  would then need a 5% chance of success in each run. With one layer it managed 2% at four tables and 0.066% at five. Its
  chance at 18 is unknown. At 18 tables, DuckDB leaves time for one run at most, even in the ideal case.
- **The machine would be large.** For 18 tables the program uses 288 qubits, but needs 406,210 real ones, because of
  **error correction**: fixing the mistakes that real qubits make.

## What this does and doesn't show

- **The queries are few and small.** QAOA ran on five, with up to five tables. Bigger ones may differ.
- **It covers left-deep plans only.** For the five-table query, DuckDB found a plan of another shape at about half the cost
  of the best left-deep one.
- **It ran on a simulator, not real hardware.** That has no errors, which flatters QAOA.
- **QAOA is a heuristic, and we tried one version.** Other versions, or more layers, might do better. When we tuned the
  angles using the right answer, it clearly beat random picks with four tables. That is impossible in practice, but
  shows room to improve.
- **The score we gave QAOA is a simpler one** that fits a QUBO at any size. It picks the best left-deep order for six of
  the seven queries. For the five-table query it prefers one that costs 3.2 times as much. Judged by that choice,
  QAOA still lost to random picks.
- **Costs are estimated rows**, not run times. Our exact search, in plain Python, could be faster.

## What others found

- **[Schönberger, Trummer and Mauerer (2023)](https://www.vldb.org/pvldb/vol17/p511-schonberger.pdf)** designed the
  yes-or-no choices we started from. They used a machine inspired by quantum computing, but not itself
  quantum. They report valid orders for up to 50 tables, often better than common methods gave.
- **[Shekar et al. (2026)](https://arxiv.org/abs/2608.20683)** also simulated QAOA for join orders, with 3 and 4 tables.
  Choosing the starting angles more cleverly made the best order up to about 5 times more common than random starts did.
- **[Uotila (2025)](https://arxiv.org/abs/2502.00362)** suggests a richer kind of score than a QUBO, and tests it on
  thousands of queries. The paper says that no real-life use of quantum computing is yet widely accepted as
  showing an advantage.

## For those who want the maths

- **Qubits.** Our QUBO needs n × (n − 2) qubits for n tables: 15 for five tables and 24 for six.
- **Orders.** There are n! ÷ 2, because swapping the first two tables changes nothing.
- **Scores.** The usual score adds up row counts. Ours adds up their logarithms, as a QUBO can only multiply two choices.
- **Tries needed.** If each try succeeds with chance p, being 99% sure takes ln(0.01) ÷ ln(1 − p) tries. For five
  tables that is 555 runs of QAOA, or 275 random valid orders.

## Reproduce it

You need Python 3.10 to 3.13. From the top folder:

```sh
python -m pip install -e ".[dev]"
python scripts/join_order.py compare        # DuckDB's plans
python scripts/qaoa_join_order.py results   # QAOA against random picks
python scripts/qaoa_join_order.py costs     # future hardware
python scripts/qaoa_join_order.py compare   # times and chart
python -m pytest tests/test_optimiser_readme.py -v -rA   # check this page
```

Every result is in [results](results), with more detail in the notes on [DuckDB's plans](notes/join-order-qubo.md) and
[QAOA](notes/qaoa-join-order.md).
