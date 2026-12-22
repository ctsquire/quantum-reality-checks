# Can a quantum computer estimate a COUNT?

Yes, and for fine estimates it needs fewer checks than a random sample. It is still a poor way
to count a table of the sizes costed here. To estimate
`SELECT COUNT(*) FROM t WHERE amount > :threshold` to within ±1% of the table's rows when about one
row in ten matches, the quantum method ran its filter 787 times and then looked at 327 rows in the
ordinary way. A random sample usually needs about 3,458 rows for that, or 9,702 to guarantee it
whatever the answer is. Two catches:

- **Each quantum filter run reads the whole table.** A sampled row is one read. On one fast-gate
  hardware profile (1 error in 10,000), a ±1% count of 4,096 rows is estimated at 59 seconds with
  real table reads, or 0.40 seconds if reads were free. DuckDB counted 100,000 rows exactly in
  0.35 ms.
- **A finer answer can cost more than counting.** At ±0.1% the quantum method ran its filter 8,026
  times. An ordinary exact count of 4,096 rows checks 4,096.

[Small-table results](../results/count-comparison.csv) ·
[Cost estimates](../results/count-estimates.csv) · [DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced both files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51021430070)

## How it works

1. Put every row number into a **superposition**, a mix of all of them at once. Measuring it gives
   one random row. The chance that the row matches is the share of rows that match, so this is
   ordinary sampling so far.
2. Add **Grover steps** before measuring. Each one runs the [quantum WHERE filter](where-search.md)
   once and changes the chance of a match in a way that magnifies small differences in the share.
3. Run that circuit many times. Each run is called a **shot** and gives one row number. Look that
   row up in the ordinary way to see whether it matches.
4. Count the matches and work back to the share, then multiply by the number of rows.

This is **amplitude estimation**, [tested separately](../../shared/README.md) on known answers. The
result comes with a **95% confidence interval**: a range that should contain the true count in at
least 95% of runs.

## What was tested

| Rows | True count | Target | Sample: rows read | Sample: intervals right | Quantum: filter runs (average) | Quantum: rows looked at (average) | Quantum: intervals right |
|---|---|---|---|---|---|---|---|
| 6 | 2 | ±10% | 104 | 192 of 200 | 20.0 | 196.0 | 8 of 8 |
| 6 | 2 | ±3% | 1,098 | 192 of 200 | 254.4 | 259.6 | 8 of 8 |
| 8 | 3 | ±10% | 104 | 190 of 200 | 7.5 | 170.0 | 7 of 8 |
| 8 | 3 | ±3% | 1,098 | 190 of 200 | 178.6 | 263.6 | 8 of 8 |
| 16 | 3 | ±10% | 104 | 198 of 200 | 9.5 | 144.8 | 7 of 8 |
| 16 | 3 | ±3% | 1,098 | 191 of 200 | 151.5 | 215.9 | 8 of 8 |

With the ±5% runs included, the true count was inside 70 of 72 quantum intervals and 1,727 of 1,800
sampled ones. Simulating the quantum circuit is slow, so a second test drew results from the exact
chances instead: 2,000 runs at each of the nine settings. The interval was right at least 98% of
the time at every one. Neither method makes sense on tables this small. An exact count of 16 rows
reads 16.

Six rows do not fill a power of two, so the circuit uses eight row numbers and two are spare. The
spare ones never match, but they thin out the share being measured, so the circuit has to measure it
more precisely to give the same answer.

## What it would cost

One whole count of 4,096 rows on the same fast-gate profile. About one row in ten matches.

| Target | Filter runs | Shots | Most steps in one shot | Real reads | Free reads | Random sample, usual | Random sample, guaranteed |
|---|---|---|---|---|---|---|---|
| ±10% | 19 | 128 | 3 | 1.2 s | 0.010 s | 35 rows | 104 rows |
| ±1% | 787 | 327 | 35 | 59 s | 0.40 s | 3,458 rows | 9,702 rows |
| ±0.1% | 8,026 | 474 | 367 | 602 s | 5.3 s | 345,732 rows | 961,364 rows |

The fair rival is the "usual" sample. Like the quantum figures, it is what the job typically takes
when one row in ten matches. Nobody knows that share in advance, but a small first sample gives a
good guess. The "guaranteed" sample reaches the target whatever the share is.

Filter runs and looks together make 147 quantum checks at ±10%, which is more than either sample
needs. From ±1% to ±0.1% they grew about 8 times, against about 100 times for sampled rows. The
quantum figures are averages over 20 simulated runs of the method. The CSV has 16 to 4,096 rows and
eight hardware profiles.

Every shot is a separate circuit, so errors cannot carry over from one to the next. The machine is
therefore sized for its longest shot, which may fail 1 time in 1,000, and the time covers all the
shots one after another. The [MIN estimates](minimum-finding.md) are stricter: they charge the whole
run as one circuit that may fail 1 time in 1,000. At 4,096 rows with real reads, that rule would make the ±1% count 1.0
to 1.24 times as long, depending on the hardware.

## What this does and doesn't show

- **The rows a random sample needs do not grow with the table.** 9,702 random rows guarantee ±1% for
  a thousand rows or a trillion. The number of quantum filter runs does not grow either, but with
  real reads each run takes longer on a bigger table: 0.50 seconds for the whole ±1% count at 16
  rows, against 59 seconds at 4,096.
- On a table smaller than the sample, an exact count reads fewer rows than sampling does.
- Precision is a share of all the rows, not of the count. If one row in ten matches, ±1% of the rows
  is ±10% of the count.
- Very fine targets mean nothing on small tables. ±0.1% of 256 rows is about a quarter of a row.
- The simulated tables have at most 16 rows and 8-bit amounts. Costs are counted up to 4,096 rows
  with 32-bit amounts.
- The method can look at a growing set of shots several times before moving on, which its confidence
  calculation does not strictly allow for. That is why the success rate was measured.
- A failed shot is one wrong yes or no among hundreds. A test adds failures at that rate, all pushing
  the answer the same way, and the ±0.1% intervals were still right at least 99% of the time.
- Cost estimates leave out preparing and measuring the row numbers, and the ordinary look at each
  measured row.
- The limits in the [WHERE search note](where-search.md) apply here too.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/count_estimation.py
python -m pytest tests/test_count_estimation.py -v -rA
```
