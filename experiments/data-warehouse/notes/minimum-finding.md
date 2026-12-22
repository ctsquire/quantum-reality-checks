# Can quantum search find the MIN?

Yes, on small simulated tables, but it did no less work than an ordinary scan. `SELECT MIN(amount)`
over 32 rows takes 32 ordinary checks. The quantum method used 35 on average: 15 checks by the quantum
filter and 20 ordinary looks at measured rows.

Its work grows more slowly, with the square root of the table, so it needs fewer checks once a table
is large enough. But a check is not a unit of time. On one fast-gate hardware profile (1 error in 10,000),
a whole run over 4,096 rows is estimated at 13 seconds with real table reads, or 0.11 seconds if
reads were free. DuckDB found the minimum of 100,000 rows in under half a millisecond.

[Search results](../results/minimum-search.csv) · [Step limits](../results/minimum-step-limit.csv) ·
[Cost estimates](../results/minimum-estimates.csv) · [DuckDB timings](classical-baseline.md) ·
[GitHub Actions run that reproduced these files](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51167394264)

## How it works

1. Pick a row at random. It is the best so far.
2. Use the [quantum WHERE search](where-search.md) to look for any row with a smaller amount.
3. If it finds one, that row becomes the best so far. Repeat until a fixed number of steps runs out.

The method cannot tell when it has reached the minimum. So the number of steps is fixed before it
starts, from the size of the table alone, and it goes on until they run out.

## How many steps are enough?

**We allow 2.7 × √N steps for N rows, which is enough to be right at least half the time.** With
block search, N is the number of blocks.

[Dürr & Høyer (1996)](https://arxiv.org/abs/quant-ph/9607014) make the same promise and prove that
22.5 × √N steps, plus 1.4 × (log₂ N)² for starting again after each new best, are enough. That is
right, but far more than needed. We charged 22.5 × √N until this was found, which was unfair to
quantum. The extra comes from three places:

- **Each search is quicker than they allow.** They charge up to 9/2 × √(N/t) steps to find one of t
  better rows. The [paper they take this from](https://arxiv.org/abs/quant-ph/9605034) says it is
  about 9/4 × √(N/t) when t is small. Adding these up exactly, instead of rounding up as they do, gives
  a proven limit of 8.4 × √N.
- **Even that is a generous limit on the average.** The exact chance of each search finding a better row
  is known, so the true average can be worked out. It is 2.68 × √N for a big table.
- **They double the average.** That is always safe, because at least half of all runs take no more than
  twice the average. It would give 5.4 × √N. But for this search the average itself is enough.

So we worked out the chance of being right, instead of a limit on it:

| Places to search | Steps allowed | Right, all values different | Right with twice the steps |
|---|---|---|---|
| 4,096 | 173 | 75% | 99% |
| 2^20 | 2,765 | 58% | 97% |
| 2^40 | 2,831,156 | 55% | 96% |
| 2^60 | 2,899,102,925 | 55% | 96% |

- **Up to 4,096 places this is exact, and covers every possible table.** The worst table is still right
  75% of the time, whichever values repeat and however full the table and its blocks are.
- **Above that we played the search out 20,000 times at each size**, drawing each result from its exact
  chance. The share right levels off at about 55%. When each value appears ten times, it is over 99%.
- **So for big tables the limit is checked, not proved.** The safer 5.4 × √N would double every MIN
  time. With free reads, quantum would then catch up at 900 to 2,700 trillion rows, about four times
  later. With real reads it would still never catch up by 2^60 rows. Past that, it would catch up with
  the slower DuckDB machine on 1 of the 8 hardware models, not 3.
- To be right 99% of the time would take about 6.4 × √N steps.

## What was tested

| Table | Rows | Correct runs | Quantum checks (average) | Steps allowed |
|---|---|---|---|---|
| Random amounts | 8 | 40 of 40 | 7.6 | 8 |
| Random amounts | 16 | 40 of 40 | 10.45 | 11 |
| Random amounts | 32 | 40 of 40 | 14.88 | 16 |
| Many equal amounts | 16 | 40 of 40 | 10.43 | 11 |
| Minimum in the first row | 16 | 40 of 40 | 10.35 | 11 |
| Minimum in the last row | 16 | 39 of 40 | 10.28 | 11 |

It got 359 of 360 runs right. On tables this small the promise of half is easy to beat, because
measuring rows at random often finds the smallest value by luck. The average is just under the limit
because a run stops when its next try would go over.

## What this does and doesn't show

- The simulated tables have at most 32 rows. Costs are counted up to 4,096 rows.
- Cost estimates charge the whole limit, 2.7 × √N quantum checks. They leave out preparing and
  measuring the row numbers, and the ordinary look at each measured row.
- Being right at least half the time is the only promise. A user who needs to be surer would
  allow more steps, or repeat the run and keep the smaller answer.
- This is the limit for this search. A cleverer search might need fewer steps.
- Negative amounts are not supported. Adding a fixed offset to every amount would get round that.
- The limits in the [WHERE search note](where-search.md) apply here too.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/minimum_finding.py
python -m pytest tests/test_minimum_finding.py -v -rA
```
