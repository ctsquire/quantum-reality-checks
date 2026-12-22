# Can quantum search run a WHERE filter?

Yes, on small simulated tables. For the query
`SELECT * FROM t WHERE amount > :threshold LIMIT 1` over 32 rows with one match, the quantum search
applied the filter 8.24 times on average, against 16.5 for an ordinary scan in random order. The
advantage shrinks on smaller tables, and the ordinary scan did better on 8 rows with three matches
(2.25 checks against 2.32). Two catches appear straight away:

- **Each quantum check reads the whole table.** At 4,096 rows, one check with real reads needs the
  equivalent of 16,956 **T gates** (the costly kind of quantum operation). If reads were free it
  would need 124. (The exact figure depends a little on the threshold.)
- **It is never certain.** With no match in 32 rows, the quantum search gave up after 23.8 checks on
  average. An ordinary scan needs all 32, but its answer is certain. The quantum search is set to
  miss an existing match up to 1% of the time, and it did miss 6 of 600 here.

These are counts of checks, not time. The [break-even analysis](break-even.md) compares
time.
[Search results](../results/where-search.csv) · [Cost estimates](../results/where-estimates.csv) ·
[GitHub Actions run that reproduced both](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50970016720)

## How it works

A **qubit** can be in a mix of 0 and 1, so a group of them can hold every row number at once. This
is called a **superposition**. Measuring it gives just one row at random, so on its own it is no
better than guessing.

1. **The oracle** is the quantum version of the filter. It reads the amount for each row number,
   compares it with the threshold, and marks the rows that pass by flipping their sign. It then
   undoes the read so nothing else changes.
2. **A Grover step** calls the oracle once and turns those hidden signs into a higher chance of
   measuring a matching row.
3. **Repeat, measure, check.** Too few or too many steps both lower the chance of success, and the
   right number depends on how many rows match. A real query does not know that. The search tries a
   random number of steps, checks the row it gets, and raises the limit after each miss.

## What was tested

| Rows | Matching rows | Correct searches | Oracle calls | Rows measured and checked | Total checks | Ordinary scan |
|---|---|---|---|---|---|---|
| 8 | 1 | 99 of 100 | 1.05 | 2.81 | 3.86 | 4.5 |
| 16 | 1 | 98 of 100 | 1.90 | 3.98 | 5.88 | 8.5 |
| 32 | 1 | 98 of 100 | 3.08 | 5.16 | 8.24 | 16.5 |
| 32 | 3 | 99 of 100 | 1.32 | 3.12 | 4.44 | 8.25 |
| 32 | 0 | 100 of 100 | 12.79 | 11.00 | 23.79 | 32 |

Figures are averages. An oracle call applies the filter to every row at once. Each measured row then
gets one ordinary check. The oracle calls also stayed under the published limit for this method,
4.5 × √(rows ÷ matching rows), or 25.46 for one match in 32 rows
([Boyer, Brassard, Høyer & Tapp, 1998](https://arxiv.org/abs/quant-ph/9605034)). The CSV also has
tables where every row matches.

The search stops once the worst-case chance of having missed a match, worked out exactly from the
paper's formula, falls to 1%.

## What this does and doesn't show

- The simulated tables have at most 32 rows. Costs are counted up to 4,096 rows.
- It finds one matching row, not all of them, and filters on one column.
- Values are whole numbers of zero or more. Simulated values have 8 bits and cost estimates use 32.
- The simulator has no hardware errors.
- Costs use the QDK's standard table read. Designs that trade extra qubits for fewer T gates exist
  and are covered in the [break-even analysis](break-even.md).
- The table must be written into the circuit in advance. That cost is not included.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/where_search.py
python -m pytest tests/test_where_search.py tests/test_qsharp.py -v -rA
```
