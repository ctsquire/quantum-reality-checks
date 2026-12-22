# Can quantum search find the MIN?

Yes, on small simulated tables, but it did more work than an ordinary scan. `SELECT MIN(amount)`
over 32 rows takes 32 ordinary checks. The quantum method used 57 on average: 31.5 checks by the
quantum filter and 25.4 ordinary looks at measured rows.

Its work grows more slowly, with the square root of the table, so it needs fewer checks on large
tables. But a check is not a unit of time. On one fast-gate hardware profile (1 error in 10,000),
a whole run over 4,096 rows is estimated at 108 seconds with real table reads, or 0.93 seconds if
reads were free. DuckDB found the minimum of 100,000 rows in under half a millisecond.

[Search results](../results/minimum-search.csv) · [Cost estimates](../results/minimum-estimates.csv) ·
[DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced both files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/RUN_ID)

## How it works

1. Pick a row at random. It is the best so far.
2. Use the [quantum WHERE search](where-search.md) to look for any row with a smaller amount.
3. If it finds one, that row becomes the best so far. Repeat until a fixed budget runs out.

The method cannot tell when it has reached the minimum, so it always spends the whole budget. In
these tests it reached the answer after 4 of its 31.5 quantum checks on average at 32 rows, and
spent the rest confirming it.

## What was tested

| Table | Rows | Correct runs | Quantum checks (average) | Published limit |
|---|---|---|---|---|
| Random amounts | 8 | 40 of 40 | 14.30 | 63.64 |
| Random amounts | 16 | 40 of 40 | 20.15 | 90.00 |
| Random amounts | 32 | 40 of 40 | 31.52 | 127.28 |
| Many equal amounts | 16 | 40 of 40 | 24.65 | 90.00 |
| Minimum in the first row | 16 | 40 of 40 | 20.48 | 90.00 |
| Minimum in the last row | 16 | 40 of 40 | 20.25 | 90.00 |

The paper promises a correct answer at least half the time
([Dürr & Høyer, 1996](https://arxiv.org/abs/quant-ph/9607014)). It got every one of 360 runs right.
The limit is the largest part of the paper's budget, 22.5 × √rows. The rest of the budget covers
preparing the row numbers before each measurement.

## What this does and doesn't show

- The simulated tables have at most 32 rows. Costs are counted up to 4,096 rows.
- Cost estimates charge the full 22.5 × √rows quantum checks, as the paper does. They leave out
  preparing and measuring the row numbers.
- Being right at least half the time is the only guarantee. A user who needs to be surer would
  repeat the run and keep the smaller answer, which costs more.
- Negative amounts are not supported. Adding a fixed offset to every amount would get round that.
- The limits in the [WHERE search note](where-search.md) apply here too.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/minimum_finding.py
python -m pytest tests/test_minimum_finding.py -v -rA
```
