# Would a quantum computer speed up a data warehouse?

## The question and the answer

A data warehouse is the big database a company uses for its reports. Could a quantum computer search
one faster?

**Not at any table size we tested, for finding a row or the smallest value.** On a trillion rows, an
ordinary database would take about 5.5 to 9.4 minutes to find one row. The best quantum method we
tried would take about 8.2 days, or 3.5 days on the most favourable hardware we modelled. Nobody has
built a machine like that yet, and this is the search that suits quantum best.

![Time to find one matching row as the table grows, for DuckDB and four kinds of future quantum computer](results/break-even-curves.png)

*Lower is faster. The thick black line is the ordinary database. The coloured lines are four designs of
future quantum computer, and "Majorana" and "Floquet code" are just parts of one design's name. The left
panel pretends that reading the table costs nothing. The other two are ways of really reading it: "block
search" is the best we tried, and "select-swap" is slower here.*

- **Finding a row: quantum catches up in theory, but only at absurd sizes.** If we stretch our formulas far
  beyond what we tested, our main hardware model meets the ordinary database at about 210 trillion trillion
  rows, a number with 27 digits. Both would then take 2 billion years. Only 5 of our 8 hardware models catch
  up at all within the range our tool can handle.
- **Finding the smallest value: quantum catches up on none of them.**
- **Free reading would change the answer.** If our main model could read the table at no cost, it would win
  at finding a row from about 27 trillion rows, where both take 2.2 hours.
- **Counting is different.** On some future machines, a quantum estimate of a count could overtake an exact
  count from about 180,000 trillion rows. That is like 180,000 tables of a trillion rows each. Checking a
  random sample of rows would still give an estimate far sooner.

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

We tested three common database queries. `WHERE` finds rows that meet a condition, `MIN` finds the smallest
value and `COUNT` counts matching rows.

1. **We timed an ordinary database.** [DuckDB](https://duckdb.org) is free and built for analysis. We ran it
   on one 4-core machine with up to 100 million rows, then used its speed to work out the time for bigger
   tables. [Details](notes/classical-baseline.md)
2. **We ran the quantum methods on small tables**, using a simulator, an ordinary program that imitates a
   quantum computer. With 32 rows and one match, the search needed 8.24 checks on average, against 16.5 for
   an ordinary scan. It found the row in 98 of 100 runs.
3. **We estimated the time on future hardware** with Microsoft's resource estimator, a tool that works out
   how many qubits and how much time a quantum program would need. We used its models of eight machines that
   might exist one day, and tables from about 1,000 rows to more than a million trillion. "A trillion rows"
   here means 2^40, about 1.1 trillion.

**What the words mean**

- A **qubit** is the quantum version of a bit. It can be in a mix of 0 and 1. A group of qubits can hold
  a mix of every row number at once, called a **superposition**. Looking at it gives only one of them.
- **Grover search** makes the row you want more likely to be the one you see. Each step uses an **oracle**,
  a set of operations that marks the rows passing the filter.
- **Amplitude estimation** uses the same steps to estimate what share of rows match. We use it for `COUNT`.
- Real qubits, called **physical qubits**, make mistakes. **Error correction** groups many of them into one
  dependable **logical qubit**, which makes every operation slower.
- A **gate** is one operation. Our **fast-gate** and **slow-gate** models differ in how long each one takes.
  The **T gate** is especially costly to protect from errors, so estimates often count T gates.
- **Majorana** is a kind of qubit still being developed. A **Floquet code** is one recipe for error
  correction.
- **Data loading** means getting the table's values into the quantum computer, which has to happen in every
  step. **QRAM** is a proposed memory that would do it quickly, but a
  [survey](https://arxiv.org/abs/2305.10310) finds a cheap version for large tables unlikely with today's
  proposals. So we give two sets of results: **real reads**, which pay for loading, and **free reads**.

We tried [three kinds of real read](notes/break-even.md#ways-to-read-the-table) and use the best for each
query. **Block search**, the best for `WHERE` and `MIN`, filters a whole block of rows at once and looks for
the right block. **Select-swap**, the best for `COUNT`, loads a block and moves the wanted row to the front.
The third goes row by row.

## Results

The **break-even** is the table size from which quantum stays faster. This table is for a trillion rows on
our main hardware model, which has fast gates and makes 1 error in 10,000 operations. `COUNT` is estimated to
within 1% of the table's rows. The first row is the best case for quantum.

| Query | DuckDB | Quantum, real reads | Break-even, real reads | Quantum, free reads | Break-even, free reads |
|---|---|---|---|---|---|
| WHERE, 1 match, number known | 5.5 to 9.4 minutes | 8.2 days | none | 25 minutes | 8.7 to 27 trillion |
| WHERE, 1 match, number unknown | 5.5 to 9.4 minutes | 26 days | none | 46 minutes | 30 to 100 trillion |
| WHERE, no match | 5.3 to 8.9 minutes | 65 days | none | 2.1 hours | 370 to 1,200 trillion |
| MIN | 4.7 to 8 minutes | 1.1 years | none | 14 hours | 23,000 to 69,000 trillion |
| COUNT within 1%, against an exact count | 6.2 to 11 minutes | 4.1 days | 530,000 trillion, or none | 990 milliseconds | 1.4 to 2.5 billion |
| COUNT within 1%, against a sample | 1.1 milliseconds to 13 seconds | 4.1 days | none | 990 milliseconds | 79 billion, or none |

"None" means none up to a million trillion rows. "Number known" means we know in advance that exactly one row
matches, which is rare in practice.

DuckDB times run from the fastest machine we measured to the slowest. The last row is different. Its short time
assumes that sampling a huge table is as quick as sampling 100 million rows. Its long time assumes that
DuckDB's sampler keeps slowing down as the table grows. "Or none" means that quantum catches up only with the
longer time.

- **Better hardware does not change the answer for `WHERE` or `MIN`.** On the most favourable of the
  eight models, the best case still takes 3.5 days, or 930 times as long as DuckDB.
- **Free reads are not always enough.** They let the best case win on 6 of the eight models. The two slow-gate
  models did not catch up at any size we checked.
- **`COUNT` with real reads overtakes an exact count on 2 of the eight models**, or on 3 against the slower
  DuckDB machine. On none does it beat a sample.
- **It would need a very large machine.** The best case above uses about 12 billion physical qubits.

**What would have to change?** A break-even is only useful if someone would wait for the answer. For our main
model, the fast-gate machine with 1 error in 10,000, to win the best case within a working day of 8 hours,
every operation would have to be about 850 times faster. If errors were also 1,000 times rarer, it would still
need to be 330 times faster. With free reads, the fast-gate machine we modelled would be fast enough.

![How many times faster quantum operations must be to win, as errors become rarer](results/break-even-sensitivity.png)

*Above the thick line, faster hardware is needed. Three lines are deadlines with real reads. The lowest is free
reads.*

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
- **The meeting point at 210 trillion trillion rows is only an extrapolation**, for the best case of `WHERE` on
  our main model. On the most favourable model it is about 4.5 trillion trillion rows, after 43 million years.
  On 3 of the 8 models `WHERE` had not caught up by the largest size the estimator can handle, and `MIN` had
  not on any.
- **DuckDB ran on one machine.** Real warehouses use many. Ten ordinary machines scan about ten times faster.
  On our main model, splitting a trillion rows across ten quantum computers makes the best case about 5.6 times
  faster with real reads, or 3.7 times with free reads.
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
  quantum filtering wins from about a billion rows. We do not find that. Its time for an ordinary database is an
  estimate, about 680 times slower than our DuckDB speed, with a "penalty" we could not find explained. Its cost
  model also leaves out error correction.
- **[QuarkDB (2026)](https://arxiv.org/abs/2611.20807)** mixes quantum and ordinary steps. It answered a set
  of database queries 2.14 times faster than PostgreSQL, a popular database, and the authors credit better
  query plans, the steps a database chooses to answer a query. Its quantum steps ran on a simulator, so this does not show how fast quantum hardware would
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

**How the time grows.** Multiply the steps by the cost of each. In theory, free reads grow as N^0.5, block search
as N^0.75, select-swap as N and row by row as N^1.5. An ordinary scan grows as N, so only the first two can catch
it on `WHERE` and `MIN`. [Our measured growth](notes/break-even.md#ways-to-read-the-table)

## Reproduce it

You need Python 3.10 to 3.13. From the top folder of the repository:

```sh
python -m pip install -e ".[dev]"
python scripts/data_loading_estimates.py   # cost of one table read
python scripts/where_search.py             # WHERE
python scripts/minimum_finding.py          # MIN
python scripts/count_estimation.py         # COUNT
python scripts/break_even.py               # the comparison and the charts
python -m pytest tests/test_warehouse_readme.py -v -rA   # check our results on this page
```

`classical-baseline --output my-results` times DuckDB on your own machine. Every result is in
[results](results), and the full comparison is in the [break-even note](notes/break-even.md).
