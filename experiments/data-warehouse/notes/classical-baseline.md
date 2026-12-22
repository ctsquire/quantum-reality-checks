# How fast is an ordinary database?

Fast enough to set a high bar. On a small four-core GitHub machine, DuckDB checked 3.0 to 4.0
**billion** rows a second. DuckDB is a free analytical database that runs inside a Python process.
Comparisons in quantum papers often assume a speed for ordinary computers. This one was measured.

| Query on 100 million rows | Middle time | Speed | One trillion rows at that speed |
|---|---|---|---|
| Find one row, `WHERE amount = x LIMIT 1` | 30.4 ms | 3.3 billion rows/s | 5.5 minutes |
| Same, but no row matches | 29.1 ms | 3.5 billion rows/s | 5.3 minutes |
| `MIN(amount)` | 26.0 ms | 3.9 billion rows/s | 4.7 minutes |
| `COUNT(*) WHERE amount > x` | 34.2 ms | 3.0 billion rows/s | 6.2 minutes |

These are for evenly spread amounts. Skewed amounts (mostly small, a few large) gave similar speeds.
"One trillion" means 2^40 rows, about 1.1 trillion, and is an extrapolation from 100 million.
[Every timing](../results/classical-timings.csv) · [Fitted speeds](../results/classical-speeds.csv) ·
[GitHub Actions run that measured them](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50970076706)

## Shortcuts make it faster still

- **Skipping blocks.** DuckDB remembers the smallest and largest value in each block of rows. When
  only one row was above the threshold, it skipped almost everything and answered in 0.47 ms
  instead of 30.4 ms.
- **Sampling.** Reading a random 1% of blocks estimated the count's share of rows to within about
  ±0.03 percentage points in 1.7 ms. Block samples suit these tables because the rows are in random
  order. Very small ones are unreliable: when asked for about 10,000 rows, up to 7 of 25 block samples
  came back empty. Asking for exactly 100,000 random rows took 176 ms, longer than counting all of them.

## What this does and doesn't show

- The tables are made up: one column of 4-byte whole numbers, in memory, in random order. Real tables are
  wider, and a trillion rows would not fit in this machine's 16 GB. Reading from disk is slower.
- "Find one row" is really a full scan. The match sits halfway through the table, but with several
  threads running, DuckDB had read almost every row by the time it stopped.
- 100 million rows is the largest size, so that building and copying a table stays well within
  the runner's memory.
- **More machines help the ordinary side more.** Real warehouses split a query across many
  machines, and ten machines give close to ten times the speed. Splitting a quantum search across
  ten quantum computers cuts the search steps each one takes only by about √10, or 3.2 times
  ([Zalka, 1999](https://arxiv.org/abs/quant-ph/9711070)). The time saved depends on how the table
  is read, and is in the [break-even analysis](break-even.md).
- GitHub's machines vary. Two other runs, on an
  [older AMD chip](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50970041019) and
  an [Intel chip](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50968916181), took
  42.5 ms and 30.9 ms for `MIN`, against 26.0 ms here. Treat these speeds as right to within about
  a factor of two.

## How it was timed

Each query ran once untimed, then nine times (25 for samples, with a new sample each time). Every
answer was checked against NumPy. The speed comes from the two largest tables, 10 million and
100 million rows. The seed is fixed, so the tables are the same every time.

## Reproduce

```sh
python -m pip install -e ".[dev]"
classical-baseline --output my-results
python -m pytest tests/test_classical.py -v -rA
```

The **Classical baseline** workflow runs the same command on GitHub and uploads both files.
