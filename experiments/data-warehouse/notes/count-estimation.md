# Can a quantum computer estimate a COUNT?

Yes, and for fine estimates it needs far fewer checks than a random sample. It is still a poor way
to count a table of the sizes costed here. To estimate
`SELECT COUNT(*) FROM t WHERE amount > :threshold` to within ±1% of the table's rows, the quantum
method ran its filter 1,114 times. A random sample that guarantees ±1% needs 9,702 rows. Two catches:

- **Each quantum check reads the whole table.** A sampled row is one read. On one fast-gate hardware
  profile (1 error in 10,000), a ±1% count of 4,096 rows is estimated at 83 seconds with real table
  reads, or 0.52 seconds if reads were free. DuckDB counted 100,000 rows exactly in 0.35 ms.
- **A finer answer can cost more than counting.** At ±0.1% the quantum method ran its filter 8,500
  times. An ordinary exact count of 4,096 rows checks 4,096.

[Small-table results](../results/count-comparison.csv) ·
[Cost estimates](../results/count-estimates.csv) · [DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced both files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50973191326)

## How it works

1. Put every row number into a **superposition**, a mix of all of them at once. Measuring it gives
   one random row. The chance that the row matches is the share of rows that match, so this is
   ordinary sampling so far.
2. Add **Grover steps** before measuring. Each one runs the [quantum WHERE filter](where-search.md)
   once and changes the chance of a match in a way that magnifies small differences in the share.
3. Run that circuit many times. Each run is called a **shot**. Count the matches and work back to
   the share, then multiply by the number of rows.

This is **amplitude estimation**, [tested separately](../../shared/README.md) on known answers. The
result comes with a **95% confidence interval**: a range that should contain the true count in at
least 95% of runs.

## What was tested

| Rows | True count | Target | Sample: rows read | Sample: intervals right | Quantum: filter runs (average) | Quantum: intervals right |
|---|---|---|---|---|---|---|
| 6 | 2 | ±10% | 104 | 192 of 200 | 225.5 | 8 of 8 |
| 6 | 2 | ±3% | 1,098 | 192 of 200 | 540.0 | 8 of 8 |
| 8 | 3 | ±10% | 104 | 190 of 200 | 155.0 | 7 of 8 |
| 8 | 3 | ±3% | 1,098 | 190 of 200 | 431.2 | 8 of 8 |
| 16 | 3 | ±10% | 104 | 198 of 200 | 133.8 | 8 of 8 |
| 16 | 3 | ±3% | 1,098 | 191 of 200 | 363.2 | 8 of 8 |

With the ±5% runs included, the true count was inside 70 of 72 quantum intervals and 1,727 of 1,800
sampled ones. Neither method makes sense on tables this small. An exact count of 16 rows reads 16.

Six rows do not fill a power of two, so the circuit uses eight row numbers and two are spare. The
spare ones never match, but they thin out the share being measured, so the circuit has to measure it
more precisely to give the same answer.

## What it would cost

One whole count of 4,096 rows on the same fast-gate profile. About one row in ten matches.

| Target | Filter runs | Shots | Most steps in one shot | Real reads | Free reads | Random sample |
|---|---|---|---|---|---|---|
| ±10% | 147 | 128 | 3 | 9.0 s | 0.055 s | 104 rows |
| ±1% | 1,114 | 327 | 35 | 83 s | 0.52 s | 9,702 rows |
| ±0.1% | 8,500 | 474 | 367 | 637 s | 5.5 s | 961,364 rows |

At ±10% the random sample needed less. Going from ±1% to ±0.1% took about 8 times as many filter
runs, against about 99 times as many sampled rows. The filter runs are averages over 20 simulated
runs of the method. The CSV has 16 to 4,096 rows and eight hardware profiles.

Every shot is a separate circuit, so errors cannot carry over from one to the next. The machine is
therefore sized for its longest shot, which may fail 1 time in 1,000, and the time covers all the
shots one after another.

## What this does and doesn't show

- **The rows a random sample needs do not grow with the table.** 9,702 random rows give ±1% for a
  thousand rows or a trillion. The number of quantum filter runs does not grow either, but with
  real reads each run takes longer on a bigger table: 0.71 seconds for the whole ±1% count at 16
  rows, against 83 seconds at 4,096.
- Precision is a share of all the rows, not of the count. If one row in ten matches, ±1% of the rows
  is ±10% of the count.
- Very fine targets mean nothing on small tables. ±0.1% of 256 rows is about a quarter of a row.
- The sample sizes hold whatever share of rows matches. If about one in ten is known to match, the
  usual formula asks for 3,458 rows at ±1% ([shared results](../../shared/results/amplitude-estimation.csv)).
- The simulated tables have at most 16 rows and 8-bit amounts. Costs are counted up to 4,096 rows
  with 32-bit amounts.
- The method can look at a growing set of shots several times before moving on, which its confidence
  calculation does not strictly allow for. That is why the success rate was measured.
- A failed shot is one wrong yes or no among hundreds. A test adds failures at that rate and checks
  that the intervals stay right as often as promised.
- Cost estimates leave out preparing and measuring the row numbers.
- The limits in the [WHERE search note](where-search.md) apply here too.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/count_estimation.py
python -m pytest tests/test_count_estimation.py -v -rA
```
