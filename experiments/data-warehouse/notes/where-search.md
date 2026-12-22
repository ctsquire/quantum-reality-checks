# Can quantum search run a WHERE filter?

Yes, on small simulated tables, and it needs few checks when a match exists. For the query
`SELECT * FROM t WHERE amount > :threshold LIMIT 1` over 32 rows with one match, it checked the
filter about 3 times on average. An ordinary scan in random order checks 16.5 rows on average.
Two catches appear straight away:

- **Each quantum check reads the whole table.** At 4,096 rows, one check with real reads needs the
  equivalent of 16,956 **T gates** (the costly kind of quantum operation). If reads were free it
  would need 124.
- **Finding nothing is expensive.** With no match in 32 rows, the quantum search used 53 checks
  before giving up, and could still have missed a match up to 1% of the time. An ordinary scan
  checks 32 rows and is certain.

These are counts of checks, not time. The break-even analysis will compare time.
[Search results](../results/where-search.csv) · [Cost estimates](../results/where-estimates.csv) ·
[GitHub Actions run that reproduced both](RUN_LINK)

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

| Rows | Matching rows | Searches | Correct | Average oracle calls | Published limit |
|---|---|---|---|---|---|
| 8 | 1 | 100 | 100 | 1.10 | 12.73 |
| 16 | 1 | 100 | 100 | 1.84 | 18.00 |
| 32 | 1 | 100 | 100 | 2.86 | 25.46 |
| 32 | 3 | 100 | 100 | 1.34 | 14.70 |
| 32 | 0 | 100 | 100 | 53.03 | none given |

The published limit is 4.5 × √(rows ÷ matching rows), from
[Boyer, Brassard, Høyer & Tapp (1998)](https://arxiv.org/abs/quant-ph/9605034). It is a worst-case
guarantee, so typical searches should come in well under it. Tables where every row matches are also in the CSV.

## What this does and doesn't show

- The simulated tables have at most 32 rows. Costs are counted up to 4,096 rows.
- It finds one matching row, not all of them, and filters on one column.
- Values are whole numbers of zero or more. Simulated values have 8 bits and cost estimates use 32.
- The simulator has no hardware errors.
- Costs use the QDK's standard table read. Designs that trade extra qubits for fewer T gates exist
  and are not covered here.
- The table must be written into the circuit in advance. That cost is not included.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/where_search.py
python -m pytest tests/test_where_search.py tests/test_qsharp.py -v -rA
```
