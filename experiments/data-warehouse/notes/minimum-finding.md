# Can quantum search find the MIN?

Yes, on small simulated tables, but it did far more work than an ordinary scan. `SELECT
MIN(amount)` over 32 rows takes 32 ordinary checks. The quantum method used 207 on average: 138
checks by the quantum filter and 69 ordinary looks at measured rows.

Its work grows more slowly, with the square root of the table, so it needs fewer checks once a table
is large enough. But a check is not a unit of time. On one fast-gate hardware profile (1 error in 10,000),
a whole run over 4,096 rows is estimated at 108 seconds with real table reads, or 0.93 seconds if
reads were free. DuckDB found the minimum of 100,000 rows in under half a millisecond.

[Search results](../results/minimum-search.csv) · [Cost estimates](../results/minimum-estimates.csv) ·
[DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced both files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50972336885)

## How it works

1. Pick a row at random. It is the best so far.
2. Use the [quantum WHERE search](where-search.md) to look for any row with a smaller amount.
3. If it finds one, that row becomes the best so far. Repeat until a fixed budget runs out.

The method cannot tell when it has reached the minimum, so it always spends the whole budget. In
these tests it reached the answer after 4 of its 138 quantum checks on average at 32 rows, and
spent the rest without knowing it was already right.

## What was tested

| Table | Rows | Correct runs | Quantum checks (average) | Published budget |
|---|---|---|---|---|
| Random amounts | 8 | 40 of 40 | 68.83 | 76.24 |
| Random amounts | 16 | 40 of 40 | 97.03 | 112.40 |
| Random amounts | 32 | 40 of 40 | 138.07 | 162.28 |
| Many equal amounts | 16 | 40 of 40 | 103.70 | 112.40 |
| Minimum in the first row | 16 | 40 of 40 | 96.72 | 112.40 |
| Minimum in the last row | 16 | 40 of 40 | 98.75 | 112.40 |

The paper promises a correct answer at least half the time
([Dürr & Høyer, 1996](https://arxiv.org/abs/quant-ph/9607014)). It got every one of 360 runs right.
The budget is 22.5 × √rows + 1.4 × (log₂ rows)². The first part pays for quantum checks. The second
pays for starting again each time a smaller value turns up.

## What this does and doesn't show

- The simulated tables have at most 32 rows. Costs are counted up to 4,096 rows.
- Cost estimates charge 22.5 × √rows quantum checks. The simulated runs used about 7 to 15% more,
  because little of the second part of the budget was needed. Estimates also leave out preparing
  and measuring the row numbers.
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
