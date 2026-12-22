# When would quantum beat an ordinary database?

**For finding rows (WHERE) and the smallest value (MIN), not at any table size we checked, once the
quantum computer has to read the table.** We checked tables from 1,000 rows to 2^60, eight models of
future hardware and three real ways to read a table. These answers use the best of the three. That
is not proof that nothing better exists.

The best case for quantum is a WHERE filter that matches exactly one row, when that is known in
advance. On a trillion rows (2^40):

- **DuckDB on one 4-core machine would take about 5.5 to 9.4 minutes.** This is extended from
  timings on up to 100 million rows.
- **An error-corrected quantum computer would take about 8.2 days, or 2,100 times as long.** That
  is with fast gates and 1 error in 10,000, and it needs about 12 billion physical qubits. On the
  most favourable hardware modelled it would still take 3.5 days, or 930 times as long.

**Quantum does gain on DuckDB as tables grow, but far too slowly to matter.** At 2^60 rows, a million
times more, it is still 95 times slower. If we extend the formulas further, the two meet at about
2^87 rows, after 2 billion years, with 500,000 trillion physical qubits. On the most favourable
hardware it is 2^82 rows and 43 million years, with 43,000 trillion physical qubits. On 3 of the 8
hardware models they had not met by the biggest table the estimator can handle.

**On those fast gates, operations would have to be about 850 times faster to break even within a
working day.** That means on 96 trillion rows, the most DuckDB can scan in that time.

**If reading the table were free, quantum would win on very big tables.** On a trillion rows it
would take 25 minutes, 4.6 times as long as DuckDB. The two would meet at about 27 trillion rows,
where both take 2.2 hours. The quantum saving in steps is real. Reading the table uses most of it up.

These results assume that the quantum computer does its costly operations one after another. A
machine with even more qubits could do many at once and be faster. So could DuckDB with more
machines.

[Break-even table](../results/break-even.csv) · [Every estimate](../results/break-even-estimates.csv) ·
[What would have to change](../results/break-even-sensitivity.csv) ·
[Past 2^60 rows](../results/break-even-extrapolated.csv) · [DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced all four files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51167394264)

![Quantum and DuckDB times for WHERE as the table grows](../results/break-even-curves.png)

The grey band above the DuckDB line allows for the slowest machine measured. A **break-even** is the
table size from which quantum stays quicker.

## Every query at a trillion rows

Fast gates, 1 error in 10,000, with the quickest real read we tried for each query. Each comparison
is with the faster DuckDB time.

| Query | DuckDB, fast to slow machine | Quantum, real reads | Compared | Quantum, free reads | Compared | Break-even rows if reads were free |
|---|---|---|---|---|---|---|
| WHERE, 1 match, number known | 5.5 to 9.4 minutes | 8.2 days | 2,100 times slower | 25 minutes | 4.6 times slower | 8.7 to 27 trillion |
| WHERE, 1 match, number unknown | 5.5 to 9.4 minutes | 26 days | 6,800 times slower | 46 minutes | 8.3 times slower | 30 to 100 trillion |
| WHERE, no match | 5.3 to 8.9 minutes | 65 days | 18,000 times slower | 2.1 hours | 24 times slower | 370 to 1,200 trillion |
| MIN | 4.7 to 8 minutes | 48 days | 15,000 times slower | 1.4 hours | 18 times slower | 210 to 640 trillion |
| COUNT within 1%, against an exact count | 6.2 to 11 minutes | 4.1 days | 940 times slower | 990 milliseconds | 370 times quicker | 1.4 to 2.5 billion |
| COUNT within 1%, against a sample | 1.1 milliseconds to 13 seconds | 4.1 days | 330 million times slower | 990 milliseconds | 940 times slower | 79 billion, or none |
| COUNT within 0.1%, against an exact count | 6.2 to 11 minutes | 41 days | 9,600 times slower | 10 seconds | 37 times quicker | 16 to 27 billion |
| COUNT within 0.1%, against a sample | 1.7 milliseconds to 13 seconds | 41 days | 2.1 billion times slower | 10 seconds | 6,100 times slower | 850 billion, or none |

![How many times slower quantum is for each query](../results/break-even-gap.png)

- **WHERE:** a real query rarely knows how many rows match, so the search has to try different
  numbers of steps. With no match it keeps trying before it gives up.
- **MIN** is charged a fixed limit, 2.7 × √N steps for N places to search. The search cannot tell when
  it has found the smallest value, but the limit depends only on N, so it is set before the run
  starts. It is just above the average needed to reach the smallest value, and is enough to be right
  at least half the time. For big tables that is checked by simulation, not proved. The limit proved in the original paper is about 8 times higher, and we used
  to charge that. [How we worked it out](minimum-finding.md#how-many-steps-are-enough)
- **WHERE and MIN are charged in different ways.** WHERE can see when it has found a match, so it stops,
  and is charged its average. MIN always spends its whole limit. The two charges are still close to
  like for like, because MIN's limit is about its own average.
- **COUNT** estimates to within 1% or 0.1% of the table's rows, when 1 row in 10 matches. If an
  estimate is good enough, an ordinary random sample gives one too. It usually needs 3,458 random
  rows for the 1% estimate, or 9,702 to guarantee it. We timed DuckDB on bigger samples than that.
  The short time assumes that sampling a huge table is as quick as sampling 100 million rows. The
  long one lets DuckDB's sampler slow down as it did in our timings, and then quantum with free reads
  would win.

These answers do not carry the same promise. The WHERE search misses a match at most 1% of the time.
MIN is only promised to be right at least half the time, and being right 99% of the time would take
about 2.4 times as many steps. The COUNT range is right 95% of the time. An ordinary scan is always
right.

## Ways to read the table

| Way of reading | How it works | Search time grows as | Best case at a trillion rows |
|---|---|---|---|
| Block search | Loads a block of rows side by side and filters all of them at once. | rows^0.76 to 0.78 | 8.2 days |
| Select-swap | Loads a block side by side, then swaps the one wanted row to the front. | rows^1.02 to 1.03 | 14 years |
| Row by row | Goes through every row for each step. This is the QDK's standard read. | rows^1.52 to 1.53 | 1.2 million years |
| Free | Pretends reading costs nothing. | rows^0.53 to 0.54 | 25 minutes |

A scan grows as rows^1, so for WHERE and MIN only block search and free reads gain on it.

**Block search** wins because it searches for the right block, not the right row. There are far fewer
blocks than rows, so it needs far fewer steps. Once a block is measured, an ordinary look through it
finds the row. The best block at a trillion rows holds 262,144 rows, which takes 8.4 million
error-corrected qubits. The free read needs 104.

- *One known match:* each matching row flips the same sign. Two matches in a block would cancel out.
- *Unknown number of matches:* each row gets its own yes or no, and the block is marked if any is
  yes. This costs about twice as much.
- *MIN:* the same algorithm searches a shorter list, the smallest value in each block. A block's
  smallest value beats the best so far exactly when some row in it does. After measuring a block,
  an ordinary look finds its smallest value. The promise covers any list, so it still holds.
- *COUNT* uses select-swap. Block search would find the share of blocks that hold a match, not the
  share of rows. With 1 row in 10 matching, nearly every big block holds one.

COUNT needs a fixed number of steps however big the table is, so with select-swap its time grows only
as rows^0.52 to 0.53. That can catch up with an exact count. On 2 of the 8 hardware models it does so
for the 1% estimate by 2^60 rows, or on 3 against the slower DuckDB time. The earliest is at
180,000 trillion rows, where both take 2 years. A sample would still be far quicker.

Select-swap comes from [Low, Kliuchnikov & Schaeffer](https://arxiv.org/abs/1812.00954); see also
[Berry et al.](https://arxiv.org/abs/1902.02134)

## Does better hardware change the answer?

The best case on a trillion rows, except for "speed-up needed". That is to break even within a
working day, on 96 trillion rows, and is explained below. "None" means none was found up to 2^60
rows.

| Hardware | Real reads | Compared | Physical qubits | Speed-up needed (96 trillion rows) | Free reads | Break-even rows if reads were free |
|---|---|---|---|---|---|---|
| Slow gates, 1 error in 1,000 | 69 years | 6.6 million times slower | 51 billion | 2.5 million times | 50 days | none |
| Slow gates, 1 error in 10,000 | 34 years | 3.2 million times slower | 12 billion | 1.3 million times | 26 days | none |
| Fast gates, 1 error in 1,000 | 17 days | 4,400 times slower | 51 billion | 1,700 times | 48 minutes | 40 to 120 trillion |
| Fast gates, 1 error in 10,000 | 8.2 days | 2,100 times slower | 12 billion | 850 times | 25 minutes | 8.7 to 27 trillion |
| Majorana, 1 error in 10,000, surface code | 75 days | 20,000 times slower | 41 billion | 7,200 times | 3.7 hours | 990 to 3,000 trillion |
| Majorana, 1 error in 10,000, Floquet code | 6.8 days | 1,800 times slower | 32 billion | 630 times | 19 minutes | 4.8 to 14 trillion |
| Majorana, 1 error in 1,000,000, surface code | 28 days | 7,300 times slower | 5.7 billion | 2,800 times | 1.4 hours | 120 to 360 trillion |
| Majorana, 1 error in 1,000,000, Floquet code | 3.5 days | 930 times slower | 9.5 billion | 300 times | 10 minutes | 1.3 to 4 trillion |

These are the QDK's models of hardware that might exist one day, not machines you can use. They also
compare billions of qubits with one ordinary 4-core machine.

## What would have to change?

A break-even is only useful if someone would wait for it. Both computers take the same time there, so
a break-even within a working day (8 hours) must be on a table that DuckDB can scan in a working day.
The **speed-up needed** is the least that puts quantum ahead from that table onwards. A month is
30 days.

| Deadline | Biggest table for DuckDB | Real reads: speed-up needed | Same, with errors 1,000 times rarer | Free reads: speed-up needed |
|---|---|---|---|---|
| A working day | 96 trillion rows | 850 times | 330 times | fast enough |
| A week | 2,000 trillion rows | 410 times | 150 times | fast enough |
| A month | 8,600 trillion rows | 300 times | 120 times | fast enough |

![Speed-up needed as errors become rarer](../results/break-even-sensitivity.png)

- **Drawing level once is easier on a tiny table.** It takes 130 times on 1,024 rows, because DuckDB
  spends most of that query starting up. Quantum would then fall behind again on bigger tables.
- **Fewer errors help, but not enough.** They allow lighter error correction. With errors a million
  times rarer, quantum is still 180 times too slow for a working day. With errors 10^15 times rarer,
  which is close to never, it is 110 times too slow.
- **With select-swap or row-by-row reads, no speed-up lasts,** because the gap keeps growing.

We changed the estimator's own settings for gate time and error rate. It works in whole nanoseconds,
so it cannot model gates hundreds of times faster. We checked that making gates 2, 5, 10 and 50 times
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

For 2^30 rows we estimate 33 seconds with free reads and 58 minutes with real ones. The two are not
quite like for like: their filter matches up to 2% of rows (section 7) and ours matches one. If we
let their 219 seconds grow with the square root of the table, it meets our DuckDB line near
500 trillion rows. If we drop error correction and charge 50 nanoseconds an operation, our own
crossing with free reads falls at 1.5 billion rows, close to theirs. That is a coincidence: both
computers take only 440 milliseconds there.

**[QuarkDB](https://arxiv.org/abs/2611.20807)** (November 2026) reports two kinds of speed-up on
1,029,842 rows (Section VI-B):

- It was 2.14 times faster than PostgreSQL and 13.53 times faster than SQLite on 33 join queries. The
  authors put this down to choosing better query plans.
- On queries Q16 and Q17 it was 2.41 and 2.90 times faster when it could mix quantum and ordinary
  steps than when it was limited to ordinary ones (Table III).

The quantum steps ran on Qulacs, a simulator on an ordinary server, and the system is built on
PostgreSQL 18.4 (Section VI-A). So this shows a gain from their mixed plans on that server. It is not
a timing of quantum hardware, and it does not include error correction. It neither supports nor
contradicts our estimates.

## What this does and doesn't show

- **The quantum times are estimates of machines that do not exist.** Only DuckDB was measured.
- **More qubits buy time, and so do more ordinary machines.** The estimator runs costly operations
  one after another. Filtering a whole block at once would be much quicker, but would need far more
  qubits. 10 ordinary machines scan about ten times faster. Splitting a trillion rows across
  10 quantum computers makes the best case about 5.6 times faster with real reads, or 3.7 times if
  reads were free. That is on fast gates with 1 error in 10,000. With free reads each computer takes
  √10, about 3.2 times, fewer steps, and each step is a little quicker on a smaller table.
- **A trillion rows on one 4-core machine is an extension of our timings.** The slowest machine we
  measured took up to 1.7 times as long as the fastest. A trillion 32-bit values would not fit in its
  memory, so a real scan could be slower.
- **Past 2^60 rows we only extended formulas.** No such table exists. We stopped where the estimator
  can no longer count the qubits, at about 2^64. By then WHERE had not caught up on either model with
  slow gates, or on Majorana with 1 error in 10,000 and the surface code. MIN had caught up on only
  1 of the 8 models, the most favourable, at about 2^92 rows and after 57 billion years. Against the
  slower DuckDB machine it had caught up on 3 of them, from about 2^89 rows and 12 billion years.
- **The table has no useful pattern or index.** An ordinary index would answer many WHERE queries
  without a scan.
- **The circuit has to be built from the table first.** That takes at least one ordinary pass over
  the data and is not charged to quantum. Nor is the ordinary look through each measured block.
- **WHERE and MIN use a stricter rule than COUNT.** Their whole run must finish without an error,
  except 1 time in 1,000. COUNT is many short circuits, so only the longest has to meet that. Judged
  by the same rule, COUNT would take up to 1.4 times as long. The strict rule makes MIN take up to
  1.1 times as long as the looser one would.
- Costs for real reads are counted on 1,000 to 16,384 rows, then extended by formulas that also match
  direct counts at 65,536 rows exactly. Free reads are counted at every size.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/break_even.py
python -m pytest tests/test_break_even.py -v -rA
```
