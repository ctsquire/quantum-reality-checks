# Can a quantum computer estimate a business figure sooner than a random sample?

## The question and the answer

A **KPI** (key performance indicator) is a figure a business tracks, such as its **conversion rate**: the share of
website visits that end in a sale. The usual shortcut is to check a random sample of visits. Could a quantum computer
get there sooner?

**In practice, no.** Say the true rate is 12%, in a table of a trillion visits, and you want an answer between 11% and 13%,
95 times in 100. An ordinary computer needs 4,057 random rows and about 1.1 milliseconds, if bigger tables cost nothing
extra. The standard quantum method would take about 3.8 days, on a machine nobody has built, because every step has to
read the whole table.

![Who estimates the rate first, at each table size and precision: a sample, a full count or a quantum computer](results/winners.png)

*Blue: a sample is quicker. Orange stripes: quantum is quicker. Grey: counting every row is quicker. In the top row,
quantum has to read the table. The bottom row pretends that reading is free. The columns are
[three prices for a sample](#it-depends-on-what-a-sample-costs). A **percentage point** is a plain step in the rate, so
±1 here means 11% to 13%. A **gate** is one quantum operation, and "fast gates" is our main model of future hardware. The
black line shows where quantum starts to win on the best hardware we modelled.*

- **Quantum does need fewer steps:** 727, against 4,057 rows for the sample. But each step is enormous.
- **A sample could take longer, but not by enough.** In our timings, samples got slightly slower on bigger tables. If that
  carried on, this one would take 7.6 seconds. The slowest way we costed would take 4.3 minutes. Both are far less than
  3.8 days.
- **Free reading would not be enough by itself.** Quantum would still take 920 milliseconds, or 870 times as long as a
  quick sample.
- **Quantum could win where sampling is slow.** If samples did keep slowing down, and reading were free, quantum would win
  from about 150 billion rows, where both take 1 second.

## Why it matters

Quantum does promise finer estimates for less work. To be 10 times more precise, a sample needs 100 times as many rows,
but quantum needs only about 10 times as many steps.

But sampling is already cheap. The same 4,057 rows will do for a million visits or a trillion. So if a report is slow,
try a random sample today. The quick kind needs rows in random order, so shuffle the table first. In date order, only 250
of 1,000 were close enough. These results give you no reason to wait for a quantum computer.

## How we tested it

1. **We checked that samples keep their promise.** We simulated 1,000 samples at each of 10 levels of precision.
   Between 941 and 968 of each 1,000 were close enough, where 950 is expected.
2. **We timed ordinary sampling** in [DuckDB](https://duckdb.org), a free database built for analysis, on [up to 100
   million rows](../data-warehouse/notes/classical-baseline.md). Bigger sizes are worked out from those timings.
3. **We ran the quantum method in a simulator**, which imitates a quantum computer. It was right in
   48 of 48 runs on tables of 8 and 16 visits. For bigger tables, we drew its results from their exact chances.
4. **We estimated the time on future hardware** with Microsoft's resource estimator, using eight models of machines that
   might exist one day.

"A trillion rows" here means 2^40, about 1.1 trillion.

**What the words mean** ([full glossary](../../GLOSSARY.md))

- A **standard error** is how far a sample's answer typically lands from the truth. For 4,057 rows it is about 0.51
  points.
- A **95% confidence interval** is a range built to contain the true rate about 95% of the time. For a sample it is
  about two standard errors either way.
- A **qubit** is the quantum version of a bit. A group can hold a mix of every row number at once, but looking at it
  gives only one of them.
- **Amplitude estimation** is the quantum way to estimate a share. Each step changes how likely you are to see a sale, by
  an amount that depends on the share. Looking many times then reveals the share.
- A **shot** is one run of the quantum program, ending in one look.
- **Real reads** charge quantum for getting the table's values in, by the quicker of two ways we costed. **Free reads**
  pretend this costs nothing. A proposed memory called **QRAM** might come close, but a
  [survey](https://arxiv.org/abs/2305.10310) finds a cheap, large one unlikely with today's proposals.

## Results

These are for a trillion rows, cheap sampling and our main hardware model, which is fast and makes 1 error in 10,000
operations. "Points" are percentage points.

| Precision, points | Sample: rows | Sample: time | Quantum: steps | Quantum: real reads | Quantum: free reads |
|---|---|---|---|---|---|
| ±10 | 41 | 1.1 milliseconds | 19 | 2.1 hours | 20 milliseconds |
| ±1 | 4,057 | 1.1 milliseconds | 727 | 3.8 days | 920 milliseconds |
| ±0.1 | 405,659 | 1.3 milliseconds | 7,341 | 38 days | 9.3 seconds |
| ±0.01 | 40,565,806 | 30 milliseconds | 85,799 | 1.3 years | 2.2 minutes |

Across the eight models, ±1 point with real reads takes from 1.3 days to 30 years. Our main one needs about 6.1 billion
qubits.

### It depends on what a sample costs

This assumption matters most, so we tried three. The table is for ±1 point.

| Sampling | What it assumes | Sample, a trillion rows | Quantum wins from, free reads |
|---|---|---|---|
| Cheap | DuckDB picks whole blocks of rows, and a bigger table costs nothing extra | 1.1 milliseconds | none |
| As measured | The same, but the small slowdown on bigger tables carries on | 7.6 seconds | 86 to 150 billion rows |
| Dear | DuckDB reads the whole table to pick rows one by one | 4.3 minutes | 2.3 to 4 billion rows |

"None" means none up to a million trillion rows. The ranges run from the slowest ordinary machine we timed to the
fastest. With real reads, the standard method wins nothing up to a trillion rows at any of the three prices. Its
few wins are on tables thousands of times bigger, against dear sampling.

**Quick sampling needs rows in random order.** Our table in date order had a rate that drifted, so only 250 of 1,000 quick
samples were within ±0.5 points. Shuffled, 950 were.

### Could a better quantum design win?

We estimated two ideas but built neither.

- **Run 100 shots at once, on 100 machines.** With free reads and the best hardware, ±5 points becomes a near-tie with a
  quick sample at a trillion rows. At ±1 point the sample is still 38 times quicker. With real reads, it stays far ahead.
- **Use a whole block of rows from each read.** As a rough estimate, ±0.2 points would take 3.2 minutes on the
  best hardware with real reads. That beats dear sampling. But it needs rows in random order, when the quick sample is
  safe too.

[More on both](notes/precision-against-reads.md#could-a-better-design-win).

## What this does and doesn't show

- **The data is made up**, with a rate of 12% throughout.
- **It covers simple shares only.** Averages, such as order value, need extra quantum work that we did not cost.
- **The quantum times are estimates.** They rely on the estimator's models of hardware and of **error correction**, the
  extra work of fixing qubits' mistakes. Starting and measuring each shot is not charged, which helps quantum.
- **Reading the table is a big assumption.** A better way may exist.
- **It covers one standard design**: one row in each step, and one shot after another. A better one might exist.
- **Big sizes are worked out, not run.** A trillion rows would not fit in the memory of the 4-core machine we timed.

## What others found

- **[Hoefler, Häner and Troyer (2023)](https://arxiv.org/abs/2307.00523)** conclude that quantum is unlikely to speed up
  jobs held back by reading ordinary data, and that savings of this kind are too small to be practical. Our results
  agree.
- **[Qute (2026)](https://arxiv.org/abs/2602.14699)**, a design for a quantum database, uses amplitude estimation for
  counts, totals and averages. It compares totals with going through every row, but we think a sample is the fairer rival
  for an estimate. Its experiments cover filtering only.
- **[Quantum bootstrap sampling (2025)](https://arxiv.org/abs/2508.17500)**, a pilot study, asks a different question: how
  far out might a sample's answer be? The authors simulated its two parts separately, on up to 8 rows, and give no
  timings.

[More on the last two](notes/precision-against-reads.md#related-work)

## For those who want the maths

- **Sample size.** For a rate p and a target of ±e, a sample needs p × (1 − p) × (1.96 ÷ e)² rows. The standard error is
  √(p × (1 − p) ÷ rows).
- **Quantum steps** grow as about 1 ÷ e, using [Iterative Amplitude Estimation](https://arxiv.org/abs/1912.05559), which
  we [tested separately](../shared/README.md#amplitude-estimation).
- **Table size.** With real reads, quantum time grows roughly as √N for N rows. Dear sampling grows as N, so quantum
  overtakes it in the end.

## Reproduce it

You need Python 3.10 to 3.13. From the top folder:

```sh
python -m pip install -e ".[dev]"
python scripts/kpi_sampling.py                      # every result and the chart
python -m pytest tests/test_kpi_readme.py -v -rA    # check the results on this page
```

Every result is in [results](results), and the full comparison is in the
[precision note](notes/precision-against-reads.md).
