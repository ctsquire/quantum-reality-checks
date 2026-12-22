# Would a quantum computer speed up a data warehouse?

## The question and the answer

A data warehouse is the big database a company uses for its reports. Could a quantum computer search
one faster?

**Not at any table size we tested, for finding a row or the smallest value.** On a trillion rows, an
ordinary database would take about 5.5 to 9.4 minutes to find one row. The best quantum method we
tried would take about 8.2 days, or 3.5 days on the most favourable hardware we modelled. Nobody has
built a machine like that yet, and this is the search that suits quantum best.

![Time to find one matching row as the table grows, for DuckDB and four kinds of future quantum computer](results/break-even-curves.png)

*Lower is faster. The thick black line is the ordinary database. The coloured lines are four kinds of
future quantum computer. The middle panel is the best method we tried. The left panel pretends that
reading the table costs nothing.*

- **Quantum does catch up in theory, but only at absurd sizes.** If we stretch our formulas far beyond
  what we tested, the two meet at about 210 trillion trillion rows. Both would then take 2 billion
  years.
- **Free reading would change the answer.** If a quantum computer could read the table at no cost, it
  would win from about 27 trillion rows, where both take 2.2 hours.
- **Counting is different.** On some future machines, a quantum estimate of a count could overtake an
  exact count, from about 180,000 trillion rows. Checking a random sample of rows would still give an
  estimate far sooner.

## Why it matters

"Quantum computers will search databases faster" is a common claim. It has a real basis. In 1996 Lov
Grover published [a quantum method for database search](https://arxiv.org/abs/quant-ph/9605043) that
needs far fewer steps. To find one row in a million, an ordinary computer may have to check all
million. Grover's method needs about 785 steps.

The catch is that a step is not a unit of time. Each quantum step has to read from the whole table
again, and each operation is much slower than on an ordinary chip. Fewer steps can still take longer.

So if you run a data warehouse, these results give you no reason to wait for quantum computers to speed
up searches. Ordinary tricks already work. In our timings on 100 million rows, a search that let the database
skip blocks of rows with no possible match took 0.47 milliseconds, against 30 when it could not.

## How we tested it

1. **We timed an ordinary database.** [DuckDB](https://duckdb.org) is free and built for analysis. We ran
   it on one 4-core machine with up to 100 million rows, then worked out the time for bigger tables from
   its speed. [Details](notes/classical-baseline.md)
2. **We built the quantum methods and ran them on small tables**, using a simulator, which is an ordinary
   program that imitates a quantum computer. With 32 rows and one match, the search needed 8.24 checks on
   average, against 16.5 for an ordinary scan. It found the row in 98 of 100 runs.
3. **We estimated the time on future hardware**, using Microsoft's resource estimator on eight models of
   machines that might exist one day. We checked tables from about 1,000 rows to more than a million
   trillion.

**What the words mean**

- A **qubit** is the quantum version of a bit. It can be in a mix of 0 and 1. A group of qubits can hold
  a mix of every row number at once, called a **superposition**. Looking at it gives only one of them.
- **Grover search** makes the row you want more likely to be the one you see. Each step uses an **oracle**,
  a circuit that marks the rows passing the filter. A **circuit** is a fixed list of quantum operations,
  also called gates.
- **Amplitude estimation** uses the same steps to estimate what share of rows match. We use it for
  `COUNT`.
- Real qubits, called **physical qubits**, make mistakes. **Error correction** groups many of them into one
  dependable **logical qubit**. This makes every operation slower. The **T gate** is an operation that is
  especially costly to protect, so estimates often count T gates.
- In the charts, **fast gates** and **slow gates** describe how quickly the hardware does one operation.
  **Majorana** is a kind of qubit still being developed. A **Floquet code** is one recipe for error
  correction.
- **Data loading** means getting the table's values into the quantum computer. It has to happen in every
  step. **QRAM** is a proposed memory that would do this quickly. A
  [survey of QRAM designs](https://arxiv.org/abs/2305.10310) finds a cheap version for large tables
  unlikely with today's proposals. We therefore give two sets of results: **real reads**, which pay for
  loading, and **free reads**, which do not.

We tried three kinds of real read and use the best one for each query. **Block search**, the best for `WHERE`
and `MIN`, filters a whole block of rows at once and looks for the right block. **Select-swap**, the best
for `COUNT`, loads a block and moves the wanted row to the front. The third goes row by row.
[How they compare](notes/break-even.md#ways-to-read-the-table)

## Results

The **break-even** is the table size from which quantum stays faster. This table is for a trillion rows and
hardware with fast gates that makes 1 error in 10,000 operations. `WHERE` finds a matching row, `MIN` finds
the smallest value and `COUNT` estimates the number of matching rows, to within 1% of the table's rows. The
first row is the best case for quantum.

| Query | DuckDB | Quantum, real reads | Break-even, real reads | Quantum, free reads | Break-even, free reads |
|---|---|---|---|---|---|
| WHERE, 1 match, number known | 5.5 to 9.4 minutes | 8.2 days | none | 25 minutes | 8.7 to 27 trillion |
| WHERE, 1 match, number unknown | 5.5 to 9.4 minutes | 26 days | none | 46 minutes | 30 to 100 trillion |
| WHERE, no match | 5.3 to 8.9 minutes | 65 days | none | 2.1 hours | 370 to 1,200 trillion |
| MIN | 4.7 to 8 minutes | 1.1 years | none | 14 hours | 23,000 to 69,000 trillion |
| COUNT within 1%, against an exact count | 6.2 to 11 minutes | 4.1 days | 530,000 trillion, or none | 990 milliseconds | 1.4 to 2.5 billion |
| COUNT within 1%, against a sample | 1.1 milliseconds to 13 seconds | 4.1 days | none | 990 milliseconds | 79 billion, or none |

Ranges run from our fastest to our slowest timing of DuckDB. "None" means none up to a million trillion
rows. "Or none" means that quantum catches up only with the slower timing. "Number known" means we know
in advance that exactly one row matches, which is rare in practice.

- **Better hardware does not change the answer for `WHERE` or `MIN`.** On the most favourable of the
  eight models, the best case still takes 3.5 days, or 930 times as long as DuckDB.
- **Free reads are not always enough.** They let the best case win on 6 of the eight models. The two with slow
  gates still did not catch up at any size we checked.
- **`COUNT` with real reads overtakes an exact count on 2 of the eight models**, or on 3 if DuckDB runs at
  its slower speed. On none does it beat a sample.
- **It would need a very large machine.** The best case above uses about 12 billion physical qubits.

**What would have to change?** A break-even is only useful if someone would wait for the answer. To win
within a working day of 8 hours, every quantum operation would have to be about 850 times faster. If errors
were also 1,000 times rarer, it would still need to be 330 times faster. With free reads, the hardware is
already fast enough.

![How many times faster quantum operations must be to win, as errors become rarer](results/break-even-sensitivity.png)

*Above the thick line, faster hardware is needed. Each line is a different deadline.*

## What this does and doesn't show

- **The quantum times are estimates, not measurements.** They depend on the estimator's assumptions. It runs
  the costliest operations one after another. A machine that did many at once would be faster, but would
  need even more qubits.
- **We tried three ways to read a table, not every possible one.** A better one might exist.
- **The tables are simple and made up.** They hold one column of whole numbers in random order, and each
  filter checks that one column. Real tables are wider, and real filters more complicated.
- **Big sizes are worked out, not run.** DuckDB was timed up to 100 million rows and the quantum circuits
  were simulated on up to 32. The real-read costs were counted on small tables, then extended by formulas
  [checked on a larger one](notes/break-even.md#what-this-does-and-doesnt-show).
- **The meeting point at 210 trillion trillion rows is only an extrapolation**, for `WHERE` in the best
  case. On the most favourable hardware it is about 4.5 trillion trillion rows, after 43 million years. No
  such table exists. `MIN` had not caught up by the size where we had to stop.
- **DuckDB ran on one machine.** Real warehouses use many. Ten machines scan about ten times faster, but
  splitting a quantum search over ten makes it only about 3.2 times faster.
- **Some costs are left out in quantum's favour**, such as building the circuit from the table.
- **The answers are not equally certain.** An ordinary scan is always right. The quantum `WHERE` may miss a
  match up to 1% of the time, `MIN` is only promised to be right at least half the time, and the `COUNT`
  range is right about 95% of the time.

## What others found

- **[Hoefler, Häner and Troyer (2023)](https://arxiv.org/abs/2307.00523)** compare one ordinary chip with an
  optimistic future quantum computer. They conclude that a speed-up is unlikely for database search,
  because of the time taken to read data. They also say that Grover-sized savings are too small to be
  practical. Our results agree.
- **[Babbush et al. (2021)](https://arxiv.org/abs/2011.04149)** reach a similar view of Grover-sized savings
  on early error-corrected machines, unless error correction improves a lot. They find much larger savings
  more promising. Their argument is general and does not cover the cost of loading a table.
- **[Krol et al. (2024)](https://arxiv.org/abs/2408.02587)** estimate a Grover-based method for planning
  factory shifts, not databases. They find that a speed-up needs very rare errors and much faster
  measurements, and that speed matters more than error rate.
- **[Qute (2026)](https://arxiv.org/abs/2602.14699)** is a design for a quantum database. It reports that
  quantum filtering wins from about a billion rows. We do not find that. Their ordinary database is an
  estimate, about 680 times slower than our DuckDB speed at that size, and their cost model leaves out
  error correction. Their chart says the ordinary time includes a "penalty", but we could not find
  what it is. They ran real quantum hardware on up to about 1,000 rows, and they too name data loading as a
  main bottleneck.
- **[QuarkDB (2026)](https://arxiv.org/abs/2611.20807)** mixes quantum and ordinary steps. It answered a set
  of database queries 2.14 times faster than PostgreSQL, a popular database, and the authors credit better
  query plans. Its quantum steps ran on a simulator, so this does not show how fast quantum hardware would
  be. It neither supports nor contradicts our results.

[A closer look at Qute and QuarkDB](notes/break-even.md#do-published-claims-agree)

## For those who want the maths

Here N is the number of rows and M is the number that match.

- **Grover steps.** With M known, the best number is about (π/4) × √(N/M). With M unknown, the search tries
  random numbers of steps and needs at most 4.5 × √(N/M) on average, if M is not a large share of N
  ([Boyer et al.](https://arxiv.org/abs/quant-ph/9605034)). [WHERE note](notes/where-search.md)
- **Finding the minimum.** [Dürr and Høyer](https://arxiv.org/abs/quant-ph/9607014) prove that
  22.5 × √N + 1.4 × (log₂ N)² steps are enough to be right at least half the time. We charge the first
  part. [MIN note](notes/minimum-finding.md)
- **Amplitude estimation.** Making a sample 10 times more precise takes about 100 times as many rows.
  Amplitude estimation takes about 10 times as many steps. When 1 row in 10 matches, ±1% took 787 steps
  and ±0.1% took 8,026. A sample usually needs 3,458 and 345,732 rows.
  [COUNT note](notes/count-estimation.md)
- **Reading the table.** The row-by-row read costs 4 × (N − 2) T gates, or 16,376 for 4,096 rows.
  [Loading note](notes/data-loading.md)

Multiply the steps by the cost of each to see how the time grows:

| Read | Steps | Cost of a step | Whole search | Growth in our estimates |
|---|---|---|---|---|
| Free | √N | about 1 | N^0.5 | N^0.53 to 0.54 |
| Block search, blocks of about √N rows | N^0.25 | √N | N^0.75 | N^0.76 to 0.78 |
| Select-swap | √N | √N | N | N^1.02 to 1.03 |
| Row by row | √N | N | N^1.5 | N^1.52 to 1.53 |

An ordinary scan grows as N, so only the first two can ever catch it on `WHERE` and `MIN`. Our estimates grow a
little faster than the theory, partly because longer runs need heavier error correction.

## Reproduce it

You need Python 3.10 to 3.13. From the top folder of the repository:

```sh
python -m pip install -e ".[dev]"
python scripts/data_loading_estimates.py   # cost of one table read
python scripts/where_search.py             # WHERE
python scripts/minimum_finding.py          # MIN
python scripts/count_estimation.py         # COUNT
python scripts/break_even.py               # the comparison and the charts
python -m pytest tests/test_warehouse_readme.py -v -rA   # check every number on this page
```

`classical-baseline --output my-results` times DuckDB on your own machine. Every result is in
[results](results), and the full comparison is in the [break-even note](notes/break-even.md).
