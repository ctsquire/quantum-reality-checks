# When would quantum beat an ordinary database?

**For finding rows (WHERE) and the smallest value (MIN), we found no table size at which it would,
once reading the table is paid for.** The best case for quantum is a WHERE filter that matches
exactly one row, when that is known in advance. On a trillion rows (2^40):

- **DuckDB on one 4-core machine would take about 5.5 to 9.4 minutes.** This is extended from
  timings on up to 100 million rows.
- **A future error-corrected quantum computer would take about 14 years, or 1.3 million times as
  long.** That is with fast gates, 1 error in 10,000, and the cheapest real way of reading the table
  that we costed. On the most favourable hardware here it would still take 5.1 years.
- **Bigger tables do not help.** The quantum search needs far fewer steps than there are rows, but
  every step has to read the whole table. The total grows as fast as the ordinary scan. Quantum
  operations would have to be about 1.5 million times faster to draw level.

**If reading the table were free, quantum would win on very big tables.** On a trillion rows it
would take 25 minutes, 4.6 times as long as DuckDB. The two would meet at about 27 trillion rows,
where both take 2.2 hours. So the quantum advantage in the number of steps is real. What is missing
is a quick way for a quantum computer to read a big table. Nobody has built one at this scale.

**COUNT does not change the picture.** With free reads, quantum beats an exact count on tables of a
few billion rows. But if an estimate is good enough, an ordinary random sample gives one too, and is
usually far quicker.

[Break-even table](../results/break-even.csv) · [Every estimate](../results/break-even-estimates.csv) ·
[What would have to change](../results/break-even-sensitivity.csv) ·
[DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced all three files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51027363960)

![Quantum and DuckDB times for WHERE as the table grows](../results/break-even-curves.png)

The thin grey band above the DuckDB line allows for the slowest machine measured. A **break-even** is the
table size from which quantum stays quicker. No line crosses by a trillion rows.

## Every query at a trillion rows

Fast gates, 1 error in 10,000. Each comparison is with the faster DuckDB time.

| Query | DuckDB, fast to slow machine | Quantum, real reads | Compared | Quantum, free reads | Compared | Break-even rows if reads were free |
|---|---|---|---|---|---|---|
| WHERE, 1 match, number known | 5.5 to 9.4 minutes | 14 years | 1.3 million times slower | 25 minutes | 4.6 times slower | 8.7 to 27 trillion |
| WHERE, 1 match, number unknown | 5.5 to 9.4 minutes | 26 years | 2.5 million times slower | 46 minutes | 8.3 times slower | 30 to 100 trillion |
| WHERE, no match | 5.3 to 8.9 minutes | 71 years | 7.1 million times slower | 2.1 hours | 24 times slower | 370 to 1,200 trillion |
| MIN | 4.7 to 8 minutes | 400 years | 45 million times slower | 14 hours | 170 times slower | 23,000 to 69,000 trillion |
| COUNT within 1%, against an exact count | 6.2 to 11 minutes | 4.1 days | 940 times slower | 990 milliseconds | 370 times quicker | 1.4 to 2.5 billion |
| COUNT within 1%, against a sample | 1.1 milliseconds to 13 seconds | 4.1 days | 330 million times slower | 990 milliseconds | 940 times slower | 79 billion, or none |
| COUNT within 0.1%, against an exact count | 6.2 to 11 minutes | 41 days | 9,600 times slower | 10 seconds | 37 times quicker | 16 to 27 billion |
| COUNT within 0.1%, against a sample | 1.7 milliseconds to 13 seconds | 41 days | 2.1 billion times slower | 10 seconds | 6,100 times slower | 850 billion, or none |

![How many times slower quantum is for each query](../results/break-even-gap.png)

- **The WHERE rows** differ in what is known. A real query rarely knows how many rows match, so the
  search has to try different numbers of steps. With no match it keeps trying before it gives up.
- **MIN** is charged its proven upper limit, 22.5 × √N steps for N rows. A typical run could be
  shorter, but nobody running it could tell when to stop.
- **COUNT** estimates to within 1% or 0.1% of the table's rows, when 1 row in 10 matches. The number
  of steps does not grow with the table. A sample usually needs 3,458 random rows for the 1%
  estimate, or 9,702 to guarantee it. We timed DuckDB on bigger samples than that. The short sample
  time assumes that sampling a huge table is as quick as sampling 100 million rows. The long one
  lets DuckDB's sampler slow down as it did in our timings. In that case quantum with free reads
  would win.
- With real reads, COUNT is the only query with a break-even: against an exact count on the most
  favourable hardware, at 180,000 trillion rows, where both take 2 years. A sample would still win.

These answers do not carry the same promise. The WHERE search misses a match at most 1% of the time.
MIN is only promised to be right at least half the time. The COUNT range is right 95% of the time.
An ordinary scan is always right.

## Three ways to read the table

| Way of reading | How it works | Quantum search time grows as |
|---|---|---|
| Row by row | Goes through every row for each step. This is the QDK's standard read. | rows^1.52 to 1.53 |
| Select-swap | Loads a block of rows side by side, then swaps the wanted one to the front. | rows^1.02 to 1.03 |
| Free | Pretends reading costs nothing. | rows^0.53 to 0.54 |

A scan grows as rows^1, so only the free read can catch up for good. We checked tables of up to
2^60 rows.

**Select-swap** ([Low, Kliuchnikov & Schaeffer](https://arxiv.org/abs/1812.00954); see also
[Berry et al.](https://arxiv.org/abs/1902.02134)) trades extra qubits for speed. At a trillion rows
the best block holds 131,072 rows. It needs 4.2 million error-corrected qubits, made from about
8.9 billion physical ones. The free read needs 104 error-corrected qubits. Without select-swap, the
same search would take 1.2 million years, 120 billion times as long as DuckDB. Leaving it out would
have been unfair to quantum.

## Does better hardware change the answer?

The best case, one known match, on a trillion rows. "Speed-up needed" is explained below. "None"
means none was found up to 2^60 rows.

| Hardware | Real reads | Speed-up needed | Free reads | Speed-up needed | Break-even rows if reads were free |
|---|---|---|---|---|---|
| Slow gates, 1 error in 1,000 | 41,000 years | 4.5 billion times | 50 days | 1,700 times | none |
| Slow gates, 1 error in 10,000 | 21,000 years | 2.2 billion times | 26 days | 810 times | none |
| Fast gates, 1 error in 1,000 | 28 years | 3 million times | 48 minutes | 1.1 times | 40 to 120 trillion |
| Fast gates, 1 error in 10,000 | 14 years | 1.5 million times | 25 minutes | fast enough | 8.7 to 27 trillion |
| Majorana, 1 error in 10,000, surface code | 120 years | 13 million times | 3.7 hours | 4.9 times | 990 to 3,000 trillion |
| Majorana, 1 error in 10,000, Floquet code | 11 years | 1.1 million times | 19 minutes | fast enough | 4.8 to 14 trillion |
| Majorana, 1 error in 1,000,000, surface code | 46 years | 5 million times | 1.4 hours | 1.9 times | 120 to 360 trillion |
| Majorana, 1 error in 1,000,000, Floquet code | 5.1 years | 570,000 times | 10 minutes | fast enough | 1.3 to 4 trillion |

These are the QDK's models of hardware that might exist one day, not machines you can use.

## What would have to change?

A break-even is only useful if someone would wait for it. Both computers take the same time at a
break-even, so to get one within a working day (8 hours), the table must be small enough for DuckDB
to scan in a working day. Quantum's best chance is the biggest such table. The **speed-up needed**
is its time on that table divided by the deadline. A month is 30 days.

| Deadline | Biggest table for DuckDB | Real reads: speed-up needed | Same, with errors 1,000 times rarer | Free reads: speed-up needed | Same, with errors 1,000 times rarer |
|---|---|---|---|---|---|
| A working day | 96 trillion rows | 1.5 million times | 640,000 times | fast enough | fast enough |
| A week | 2,000 trillion rows | 1.6 million times | 640,000 times | fast enough | fast enough |
| A month | 8,600 trillion rows | 1.6 million times | 640,000 times | fast enough | fast enough |

![Speed-up needed as errors become rarer](../results/break-even-sensitivity.png)

- **With real reads, no speed-up creates a lasting lead.** Closing the gap only draws level, because
  both times then grow together. The gap in the table is the constant factor that is missing.
- **Fewer errors help, but not enough.** They allow lighter error correction. Making errors
  1,000 times rarer cuts the speed-up needed for a working day from 1.5 million to 640,000 times. At
  a million times rarer, quantum is still 410,000 times too slow. We also tried errors 10^15 times
  rarer, which is close to never. Even then it is 180,000 times too slow.
- **With free reads, fast hardware is already good enough** by this measure. Slow gates are not.

We changed the estimator's own settings for gate time and error rate. It works in whole nanoseconds,
so it cannot model gates a million times faster. We checked that making gates 2, 5, 10 and 50 times
faster shortens every run by exactly that much, and extended that rule.

## Do published claims agree?

**[Qute](https://arxiv.org/abs/2602.14699)** (February 2026) reports that quantum filtering overtakes
an ordinary database at about 2^30 rows. We do not find that, for three reasons:

- *The ordinary computer is much slower in their model.* Figure 5 puts the crossing at 219 seconds.
  For 2^30 rows, DuckDB would take about 320 milliseconds, about 680 times quicker. Their ordinary
  line is also an estimate, labelled as including a "penalty" that the text does not explain.
- *Error correction is left out.* Their cost model (section 6) includes gate errors and the time
  qubits hold their state, but not the cost of correcting errors. They ran real hardware, a 72-qubit
  machine, on up to 2^10 rows, and used the model beyond that (section 7).
- *Reading the table.* They name moving data into the quantum computer as the main bottleneck of
  today's designs (section 8), and we agree.

Where we can compare, their quantum time is not too optimistic. With free reads we estimate
33 seconds for that table, less than theirs. If we keep their 219 seconds and let it grow with the
square root of the table, it meets our DuckDB line near 500 trillion rows. If we drop error
correction and charge 50 nanoseconds an operation, our own crossing falls at 1.5 billion rows, close
to theirs. That is a coincidence: both computers take only 440 milliseconds there.

**[QuarkDB](https://arxiv.org/abs/2611.20807)** (November 2026) reports being 2.14 times faster than
PostgreSQL and 13.53 times faster than SQLite on 33 join queries over 1,029,842 rows (Section VI-B).
This does not conflict with our result, because it answers a different question. QuarkDB is built on
PostgreSQL 18.4, and its quantum parts ran on a simulator on an ordinary server (Section VI-A). The
authors put the gain down to choosing better query plans. They do not claim that quantum hardware
was faster. The paper does not say which of those queries used a quantum step, so we could not check
that.

## What this does and doesn't show

- **The times are estimates of machines that do not exist.** Only the DuckDB times were measured.
- **A trillion rows on one 4-core machine is an extension of our timings.** The slowest machine we
  measured took up to 1.7 times as long as the fastest. A trillion 32-bit values would not fit in its
  memory, so a real scan could be slower.
- **More machines help the ordinary scan more.** 10 machines scan about ten times faster. Splitting
  a quantum search across 10 machines makes it only about 3.2 times faster.
- **Real reads might be made quicker.** The estimator runs costly operations one after another.
  Running many at once needs many more qubits. Free reads are the limit of that idea, so the truth
  for a cleverer design lies between the two columns.
- **We tested three ways to read, not every possible one.** The table has no useful pattern or index.
  An ordinary index would answer many WHERE queries without a scan.
- **The circuit has to be built from the table first.** That takes at least one ordinary pass over
  the data and is not charged to quantum.
- **WHERE and MIN use a stricter rule than COUNT.** Their whole run must finish without an error,
  except 1 time in 1,000. COUNT is many short circuits, so only the longest has to meet that. Judged
  by the same rule, COUNT would take up to 1.4 times as long. The strict rule makes MIN take up to
  1.2 times as long as the looser one would.
- Costs for real reads are counted on 1,000 to 16,384 rows, then extended by formulas that also match
  a direct count at 65,536 rows exactly. Free reads are counted at every size.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/break_even.py
python -m pytest tests/test_break_even.py -v -rA
```
