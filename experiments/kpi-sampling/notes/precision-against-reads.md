# Can quantum estimate a KPI sooner than a sample can?

**Not for any precision a business would ask for, as long as an ordinary computer can take a quick
random sample.** Take a conversion rate of about 12%, to within ±1 percentage point, on a table of a
trillion rows (2^40):

- **An ordinary sample needs 4,057 random rows and about 1.1 milliseconds.** The rows needed do not
  depend on the size of the table.
- **A future error-corrected quantum computer would take about 3.8 days, or 310 million times as
  long.** It needs only 727 steps, but every step has to read the whole table.
- **Even if reading the table were free, it would take 920 milliseconds, still 870 times as long.**

**Up to a trillion rows, quantum wins only if two things are true.** Reading a table must cost a
quantum computer nothing, and sampling must get slower for an ordinary computer as the table grows. DuckDB's quick
sampler did slow down a little in our timings. If that carries on, quantum with free reads would win
at ±1 point from about 130 billion rows, where both take 870 milliseconds. Nobody has built such
free reads.

**With real reads, quantum can catch up too, but only on tables far bigger than that.** The earliest
case we found is a very rough answer (±10 points) from 52 trillion rows. It needs the best quantum
hardware, and an ordinary computer that reads the whole table to pick 41 rows.

**The usual promise is true, but beside the point.** Quantum does need far fewer looks for a finer
answer: 10 times finer costs it about 10 times the steps, against 100 times the rows for a sample.
At ±0.01 points that still leaves it 1.4 billion times slower with real reads.

[Who wins, and from what size](../results/winners.csv) · [Quantum times](../results/quantum-times.csv) ·
[Sample sizes](../results/sample-sizes.csv) · [Quantum work](../results/quantum-work.csv) ·
[DuckDB timings](../../data-warehouse/notes/classical-baseline.md) ·
[GitHub Actions run that reproduced the results files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51087725904)

![Who estimates the rate first, at each table size and precision](../results/winners.png)

Each square is one table size and one target. **Precision here is always in percentage points of the
rate**, not a share of it: ±1 on a rate of 12% means 11% to 13%.

## A trillion rows

Quick sampling. Fast gates, 1 error in 10,000. "Real reads" are the cheapest real way of reading the
table that we costed for this job.

| Target, points | Sample: rows | Sample: time | Quantum: steps | Quantum, real reads | Compared | Quantum, free reads | Compared |
|---|---|---|---|---|---|---|---|
| ±10 | 41 | 1.1 milliseconds | 19 | 2.1 hours | 7.2 million times slower | 19 milliseconds | 18 times slower |
| ±1 | 4,057 | 1.1 milliseconds | 727 | 3.8 days | 310 million times slower | 920 milliseconds | 870 times slower |
| ±0.1 | 405,659 | 1.3 milliseconds | 7,341 | 38 days | 2.6 billion times slower | 9.3 seconds | 7,300 times slower |
| ±0.01 | 40,565,806 | 30 milliseconds | 85,799 | 1.3 years | 1.4 billion times slower | 2.2 minutes | 4,500 times slower |

Reading the table row by row is far slower: ±1 point would take about 930 years. So "real reads"
here means the quicker **select-swap** read, which uses extra qubits to save time.

The samples are the usual size: what the job typically needs at this rate. That is the fair rival,
because the quantum steps are averages too. A sample that guarantees ±1 point whatever the rate
needs 9,702 rows. With quick sampling, quantum loses to that one as well, at every target and table
size.

A sample is never bigger than the table. If the target needs as many rows as the table has, the
ordinary computer counts every row instead. It also does so whenever counting is quicker.

## It depends on what a sample costs

This is the assumption that matters most, so we tried three. All come from
[DuckDB timings](../../data-warehouse/notes/classical-baseline.md) on up to 100 million rows.

| Assumption | Where it comes from |
|---|---|
| Cheap | DuckDB's **block sampler**, which skips most of the table. 100,000 rows took 1.1 milliseconds, and each extra one 0.71 nanoseconds. We assume a bigger table costs nothing extra. |
| As measured | The same sampler, which also took 0.0069 nanoseconds longer for each row in the table. We assume that carries on. |
| Dear | DuckDB's **row sampler**, which reads the whole table to pick rows one by one. Each extra sampled row took 1,600 nanoseconds. Counting everything is often quicker, and is used when it is. |

With **free reads**, quantum wins on tables from this many rows. The ranges run from the slowest
ordinary machine we timed to the fastest.

| Target, points | Cheap sampling | As measured | Dear sampling | Time for both, dear sampling |
|---|---|---|---|---|
| ±10 | none | 1.3 to 2.2 billion | 23 to 40 million | 14 milliseconds |
| ±1 | none | 73 to 130 billion | 1.9 to 3.3 billion | 790 milliseconds |
| ±0.1 | none | 780 billion to 1.4 trillion | 18 to 33 billion | 8.5 seconds |
| ±0.01 | none | 12 to 21 trillion | 220 to 380 billion | 2.2 minutes |

"None" means none up to 2^60 rows, a million trillion. So up to a trillion rows, quantum with free
reads wins 0, 17 or 40 of the 160 squares in the chart, depending only on the cost of a sample.

With **real reads**, quantum wins nothing up to a trillion rows under any assumption. Beyond that:

- Its time grows only about as fast as the square root of the table. So on an enormous table it does
  overtake an ordinary computer that has to read every row.
- With dear sampling and a target of ±10 points, that happens from about 1,200 trillion rows, where
  both would take 3.3 days. It is from 150 trillion rows on the best hardware, or 52 trillion
  if the ordinary computer is the slowest we timed.
- Sampling as measured is overtaken too, but only from 260,000 trillion rows on the best hardware,
  or 90,000 trillion against that slowest computer.
- These wins are hard to take seriously. The first needs an ordinary computer to read the whole of
  that table in order to pick 41 rows.

**What does not depend on the cost of a sample:** no win with real reads on tables up to a trillion
rows. **What does:** every win with free reads.

### Which assumption is right?

It depends on the table. Block sampling takes whole blocks of 2,048 neighbouring rows, so it is only
safe when the rows are in random order. We made a table where the rate drifts between 6% and 18%
over time, and asked for ±0.5 points:

- in random order, 950 of 1,000 block samples were within the target;
- in date order, only 250 of 1,000 were, and the real precision was about ±2.9 points.

The table in date order would need about 33 times as many blocks for the same precision. At the speed
above, that adds less than half a millisecond. So the danger of block sampling is a wrong answer that
nobody notices, more than a slow one. Shuffling the rows once beforehand removes it.

## Would better hardware or a finer target help?

±1 point on a trillion rows. The first three columns of results use cheap sampling.

| Hardware | Real reads | Slower by | Free reads: slower by | Free reads, sampling as measured: wins from |
|---|---|---|---|---|
| Slow gates, 1 error in 1,000 | 30 years | 900 billion times | 2.5 million times | 250 to 430 trillion |
| Slow gates, 1 error in 10,000 | 15 years | 460 billion times | 1.3 million times | 130 to 230 trillion |
| Fast gates, 1 error in 1,000 | 7.3 days | 600 million times | 1,600 times | 140 to 240 billion |
| Fast gates, 1 error in 10,000 | 3.8 days | 310 million times | 870 times | 73 to 130 billion |
| Majorana, 1 error in 10,000, surface code | 31 days | 2.5 billion times | 7,300 times | 640 billion to 1.1 trillion |
| Majorana, 1 error in 10,000, Floquet code | 2.8 days | 230 million times | 650 times | 54 to 94 billion |
| Majorana, 1 error in 1,000,000, surface code | 11 days | 890 million times | 2,400 times | 210 to 360 billion |
| Majorana, 1 error in 1,000,000, Floquet code | 1.3 days | 110 million times | 360 times | 30 to 51 billion |

These are the QDK's models of hardware that might exist one day. With real reads, the fourth row
needs about 6.1 billion physical qubits.

**How far off is a win against cheap sampling?**

- *Free reads.* The closest quantum came was 12 times slower on fast gates, or 3.8 times slower on
  the best hardware. Both are at ±10 points. Even that flatters quantum: the sample needs 41 rows,
  but we charged it for about 98,000, the smallest block sample we used.
- *Free reads, finer targets.* A finer target helps quantum. We tried [targets far beyond any
  KPI](../results/finer-targets.csv), each 10 times finer than the last. On fast gates it first wins
  at ±0.000001 points, on tables from 7,100 trillion rows, where both take 28 days.
- *Real reads.* A finer target does not help. A sample that fine needs a bigger table to draw from,
  and a bigger table makes each quantum read slower. At its closest, quantum stayed 11 million to 19
  million times behind on fast gates.

## Does each side deliver what it promises?

**The sample-size formula** is rate × (1 − rate) × (1.96 ÷ target)². We tried it 1,000 times at each
of 10 targets from ±10 to ±0.01 points. The samples within the target numbered 941 to 968 of 1,000,
where 950 is expected. The four largest sizes were simulated from the exact distribution instead of
drawing every row.

**Sampling each group of customers separately** (stratified sampling) can save rows, but only if the
groups convert at very different rates. The first split takes from each group by its size. The best
split takes more from groups that are harder to predict, which needs a guess at their rates.

| Groups | Rows saved, split by size | Rows saved, best split |
|---|---|---|
| Similar: 11%, 13% and 15% | 0.17% | 0.39% |
| Different: 4%, 16% and 48% | 16% | 27% |
| Very different: 0.75% and 57% | 48% | 73% |

We left these savings out of the comparison, which favours quantum.
[All sampling results](../results/sampling-designs.csv).

**The quantum method** is [amplitude estimation](../../shared/README.md), on the same circuit as the
[COUNT experiment](../../data-warehouse/notes/count-estimation.md). It gives a range that should
hold the true rate at least 95% of the time.

- *The whole circuit* ran on tables of 8 and 16 visits. The range was right in 48 of 48 runs.
- *At the real targets* the tables are too big to simulate. The method only ever sees yes or no
  results, so we drew those from their exact chances. The range was right in 990 to 997 of 1,000
  runs at every target. The Q# circuit, with one qubit standing in for the table, agreed.
- *At ±0.01 points* it puts up to 3,885 Grover steps in one shot, and still works. Error correction
  is sized for that longest shot, which may fail 1 time in 1,000. With failures at that rate, all
  pushing the same way, the range was right in 982 to 998 of 1,000 runs across the targets.

## Related work

**[Qute](https://arxiv.org/abs/2602.14699)** (February 2026) maps COUNT, SUM and AVG to amplitude
estimation (Table 2 and section 4.3), as we do for a rate. Its Table 2 sets a quantum cost of about
1/ε for a precision of ε against an ordinary cost of N, a full pass over the table. That is right
for an exact total, but an estimate should be compared with a sample, which does not grow with N
either. Section 4.3 says the gain relies on quick quantum access to the data, "e.g. via QRAM", which
is our free reads. The prototype runs filtering only (section 7), so the paper has no measured
result for these three.

**[Quantum bootstrap sampling](https://arxiv.org/abs/2508.17500)** (Yu and Jahan, August 2025) asks
a different question: once you have a sample, how wrong might its answer be? The **bootstrap**
answers it by resampling the sample many times. The authors build a circuit that does the resampling
and counting (section 4), and call it a pilot study. They argue that each resample then takes one
measurement (section 4.4). They simulated the two halves of the circuit separately, on up to 8 rows, and both
gave the right output (section 5). They report no timings against an ordinary computer. The circuit relies on QRAM
too (section 4), but only for the sample, which is far smaller than the table. For a simple rate
like ours, a formula gives the same margin of error directly.

## What this does and doesn't show

- **Quantum times are estimates of machines that do not exist.** DuckDB was timed on up to 100
  million rows on one 4-core machine, and extended from there. A trillion rows would not fit in its
  memory.
- **The rate is 12% throughout.** Rarer events need a smaller sample for the same number of points.
- **The quantum method is a little too careful.** At this rate its ranges came out at 65% to 74% of
  the width allowed, because it guards against a rate of 50%. A version tuned to the rate could stop
  sooner. That would not close any gap in the first table.
- **A yes-or-no column would be quicker to read.** We cost 32-bit values, because that is what
  DuckDB was timed on. On 4,096 rows, a [one-bit column](../results/column-width.csv) makes a
  quantum step 3.6 times cheaper with real reads, or 3.1 times with free reads. DuckDB would read it
  faster too, which we did not time. This saving and the one above, together, could bring the closest free-read
  case, ±10 points on the best hardware, to about level.
- **Quantum gets some help.** Preparing and measuring each shot, and the ordinary look at the row it
  gives, are not charged. Nor is building the circuit from the table.
- **Averages, such as order value, need extra quantum work** that is not costed here.
- We tested three ways to read the table, not every possible one. The slowest, row by row, is in the
  results files.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/kpi_sampling.py
python -m pytest tests/test_kpi_sampling.py -v -rA
```
