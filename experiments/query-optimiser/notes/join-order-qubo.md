# Choosing a join order: what a quantum optimiser has to beat

On these seven queries, very little room is left. DuckDB chose its join order in under 0.3
milliseconds. By the usual score its plan was as good as the best possible plan for six of them,
and 4% worse for the seventh. No quantum code runs here. This note sets up the problem and the
ordinary rivals for [the next step](https://github.com/ctsquire/quantum-reality-checks/issues/17).

A database **joins** tables two at a time, matching rows such as customers with their orders. The
answer is the same in any order, but the amount of work is not. The usual score is the number of
rows every join produces, added up. Researchers call it **C_out**. Lower is better.

[Plans](../results/join-order-plans.csv) · [Encodings](../results/join-order-encodings.csv) ·
[Random queries](../results/join-order-agreement.csv) ·
[Timings](../results/join-order-timings.csv) ·
[DuckDB's raw estimates](../results/join-order-instances.json) ·
[GitHub Actions run that timed the queries](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51019602658) ·
[run that rebuilt every other file](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51026545907)

## The queries

The tables and questions come from TPC-H, a standard database benchmark, at about 6 million order
lines (scale factor 1). DuckDB 1.5.6 supplied every row estimate. A **left-deep** plan starts with
two tables and adds one table at a time. A plan of any shape may also join two groups of tables.

| Query | Tables | Best left-deep cost | Best cost, any shape | DuckDB's plan | DuckDB chose the order in | DuckDB ran the query in |
|---|---|---|---|---|---|---|
| Q3 | 3 | 139,028 | 139,028 | 139,028 | 0.08 ms | 17.6 ms |
| Q11 | 3 | 36,251 | 36,251 | 36,251 | 0.06 ms | 1.4 ms |
| Q10 | 4 | 837,917 | 837,917 | 837,917 | 0.10 ms | 26.5 ms |
| Q21 | 4 | 81,257 | 81,257 | 81,257 | 0.11 ms | 19.3 ms |
| Q2 | 5 | 59,113 | 29,913 | 29,913 | 0.11 ms | 2.4 ms |
| Q5 | 6 | 337,259 | 337,259 | 337,259 | 0.27 ms | 18.9 ms |
| Q7 | 6 | 110,458 | 110,458 | 115,232 | 0.19 ms | 16.4 ms |

Costs are estimated rows, all scored by the same formula. Times are the middle of nine runs on a
four-core GitHub machine. The run time includes planning. These are cut-down queries that only count
the joined rows (`SELECT count(*)`), so they are not run times for the real TPC-H questions.

- **Left-deep plans can miss the best plan.** For Q2 the best one costs twice as much as DuckDB's.
  The quantum encoding here can only describe left-deep plans.
- For Q7 the cheapest plan first pairs two one-row country tables that have no condition linking
  them. DuckDB did not.
- An exact search written in plain Python (dynamic programming, which builds the best plan for
  small groups of tables and reuses them) took at most 0.1 ms. It is not a fair race with DuckDB,
  which also has to work out the row estimates in its time.

## The problem as yes/no choices

Quantum optimisers need a **QUBO**: a list of yes/no choices and a score to minimise, built only
from single choices and pairs of choices. Each choice needs one **qubit**, a quantum bit.

The choices follow [Schönberger, Trummer & Mauerer
(2023)](https://www.vldb.org/pvldb/vol17/p511-schonberger.pdf), Section 4.1: "is this table already
present in this join?" Two rules make the choices a real order. Each join holds exactly one more
table than the last (term HV_a), and a table stays once it has been joined (HV_b). Breaking a rule
adds a penalty.

The difficulty is the cost. A row count multiplies many numbers together, but a QUBO may only
multiply two choices. The paper approximates the cost with extra choices. This project uses two
scores that need none:

| Score | What the QUBO's energy equals | Works for |
|---|---|---|
| `c_out` | C_out itself, with no approximation | 3 to 5 tables, unless they are too large (see the limits below) |
| `log` | The **logarithm** of each join's row count, added up | Any number of tables |

**Why C_out fits up to five tables.** When a join holds exactly two tables, each pair can carry its
own row count. When only one or two tables are missing, the missing ones can do the same. Up to
five tables, every join is one of these. With six tables, the join of three is not: it has 20
possible row counts, and single choices and pairs can only set 15 of them independently.

**Why logarithms always fit.** The logarithm of a product is a sum. This is the paper's LogIntCard
(Section 4.2.1), added up over the joins. The paper gives each join condition its own choice; here
that choice is replaced by the product of the two table choices it depends on. The catch is that
adding logarithms is the same as multiplying the row counts, not adding them.

### How often does the log score pick the right order?

It found the best left-deep order for six of the seven TPC-H queries. For Q2 it picked one costing
3.2 times as much. On made-up random queries, 200 for each shape of query:

| Tables | Best order found | Worst miss |
|---|---|---|
| 3 | 600 of 600 | none |
| 4 | 574 of 600 | 6.56 times the best cost |
| 5 | 538 of 600 | 4.23 times |
| 6 | 495 of 600 | 6.86 times |

So a perfect quantum optimiser given the log score would still pick the wrong order for about one
in six of the random six-table queries.

### Is the encoding right?

The tests try **every** combination of choices, not a sample. For all seven queries, plus random
and deliberately awkward ones:

- the energy of every valid order equals its cost, once a fixed constant (`offset`) is included;
- every invalid combination scores worse than every valid one.

| Tables | Qubits | Combinations | Valid orders | Paper's qubits, before its cost approximation |
|---|---|---|---|---|
| 3 | 3 | 8 | 3 | 5 |
| 4 | 8 | 256 | 12 | 14 |
| 5 | 15 | 32,768 | 60 | 27 |
| 6 | 24 | 16,777,216 | 360 | 44 (Q7) or 48 (Q5) |

Swapping the first two tables changes nothing, so half of all orders are duplicates. The last join
always holds every table, so it needs no choices. The paper's count leaves it out too.

The penalty is worked out, not guessed. As in Section 4.3 of the paper, it is the largest possible
cost plus a little, so no saving can pay for breaking a rule.

## What this does and doesn't show

- **Exact C_out is likely to be hard on quantum hardware**, though this has not been tested. Its
  penalty must exceed the worst order's cost, which is enormous. For Q10 it is about 700,000 times
  the best cost, so the differences that matter are tiny beside it. For the log score the penalty is
  2 to 10 times the best cost.
- **Exact C_out also runs out of digits on large tables.** Ordinary computer numbers hold about 16
  digits. When the penalty is a trillion times the cost, the last digits of the cost are rounded
  away and the wrong order can come out best. `encode` works out the largest possible rounding error
  and refuses, with a clear message, if that could change the best order. The limit is cautious: it
  refused 66 of the 600 random five-table queries, 2 of the 600 with four tables and none with
  three. It is stricter still on very big tables. Of 300 made-up queries joining five tables of
  10,000 to 1 billion rows, it refused 271, although only 74 to 80 would have gone wrong,
  depending on the Python version. None of the TPC-H queries here is affected.
- The paper recommends finding a suitable, smaller penalty by experiment. That would give up the
  promise that every invalid answer scores worse, so it is not done here.
- All costs are **estimates**. Q2 was expected to return 5,131 rows and really returned 642. A better
  score does not always mean a faster query, and only DuckDB's own plans were run.
- Row counts are modelled as table sizes multiplied by one share per join condition. DuckDB's own
  estimates mostly agree. For Q5 they differ: DuckDB puts its plan at 604,950, not 337,259,
  because it expects 278,397 final rows. The model expects 10,707 and the true answer is 7,243.
- The queries are simplified: subqueries are dropped, one condition in Q5 is written in an
  equivalent way, and Q7 keeps one of its two country pairings.
- Two TPC-H queries of this size are left out. Q18 joins the same three tables as Q3, and its only
  filter is a subquery, so without it there is little new to test. Q9 is explained next.
- The model only knows the conditions a query spells out. If a = b and b = c, it does not notice
  that a = c. In Q5 a test shows this does not change the best order. Q9 is left out because
  DuckDB's plan relies on such a hidden condition and would be scored unfairly.
- Seven small queries are a check, not a survey. Exact search slows down sharply as tables are
  added, and that is where quantum optimisers are hoped to help. Nothing here tests that.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/join_order.py instances  # downloads DuckDB's tpch extension the first time
python scripts/join_order.py compare
python scripts/join_order.py timings --output my-results
python -m pytest tests/test_join_order.py -v -rA
```

The **Join order** workflow runs the first three on GitHub, checks that the rebuilt files match
the committed ones exactly, and uploads the timings.
To use a QUBO elsewhere, call `encode(query, "c_out")` or `encode(query, "log")` in
`reality_checks.query_optimiser.qubo`. It offers `to_ising()` for quantum circuits and
`bits_to_order()` to read an answer back.
