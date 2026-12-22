# quantum-reality-checks

[![CI](https://github.com/ctsquire/quantum-reality-checks/actions/workflows/ci.yml/badge.svg)](https://github.com/ctsquire/quantum-reality-checks/actions/workflows/ci.yml)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-blue)](https://mypy.readthedocs.io/en/stable/command_line.html#cmdoption-mypy-strict)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

**Does a quantum computer actually beat an ordinary computer for real data jobs, and if so, when?**

**Not in practice, for the three data jobs we tested.** In our main comparisons, quantum won only on tables of
thousands of trillions of rows, or if reading a table cost it nothing, which nobody can do today. Protecting secrets is
different: quantum computers may one day break today's encryption, so data that must stay secret for decades probably
needs protecting now.

| Question | Short answer | Details |
|---|---|---|
| Would quantum search speed up SQL queries on a data warehouse? | **Not at any size we tested, for finding a row or the smallest value.** A data warehouse is a company's main database for reports, and SQL is how you ask it questions. On a trillion rows, an ordinary database would take 5.5 to 9.4 minutes to find one row. The best quantum method we tried would take about 8.2 days. Quantum might beat a full count of an enormous table, but a random sample would give an estimate sooner. | [experiments/data-warehouse](experiments/data-warehouse/README.md) |
| Can quantum estimate a KPI to within ±1 percentage point with fewer reads than sampling? | **Fewer steps, yes. Sooner, in practice, no.** A KPI is a business figure, such as the share of visits that end in a sale. On a trillion rows, a quick sample would take about 1.1 milliseconds if bigger tables cost nothing extra, or 7.6 seconds if they slow it down as in our timings. The standard quantum method would take about 3.8 days. It could win where sampling is slow, mostly if reading the table cost nothing. | [experiments/kpi-sampling](experiments/kpi-sampling/README.md) |
| When does UK data need to be protected against future quantum attacks? | **For records that must stay secret for decades, probably already.** Going by experts' average answers, there is at least an 81% chance that a code-breaking quantum computer arrives within 30 years of the start of 2027, and a 5% to 49% chance within 6. Nobody knows the date. | [experiments/uk-quantum-safe](experiments/uk-quantum-safe/README.md) |
| Can a quantum optimiser choose better query plans than a real database? | **Not in our tests.** A query plan is how a database chooses to answer a question, such as which tables to combine first. On five small queries, the quantum method QAOA never beat the database's own plan. Against picking at random, it was better with three tables, about the same with four and about half as good with five. Setting it up would also take longer than ordinary planning. Its success on bigger queries is unknown. | [experiments/query-optimiser](experiments/query-optimiser/README.md) |

Every quantum time is an estimate for a machine that does not exist yet. New to the words? See the
[glossary](GLOSSARY.md).

## Why this repo exists

Quantum computers are often said to make everything faster. We treated that like any claim about a slow report: measure,
don't assume.

## What we learned

- **Fewer steps does not mean less time.** To estimate a rate of 12% to within 1 percentage point, quantum needs 727 steps
  and a random sample needs 4,057 rows. But each quantum step has to read the whole table.
- **Reading the table is the biggest obstacle.** If it cost nothing, finding one row in a trillion would take 25 minutes,
  not 8.2 days.
- **Ordinary methods are hard to beat.** The database chose its plan for each of seven queries in under 0.3 milliseconds.
- **Encryption is the exception.** Breaking it means a long calculation on a short key, not reading a huge table.
  A sister project, the [UK Post-Quantum Readiness Tracker](https://ctsquire.github.io/uk-post-quantum-readiness-tracker/),
  checks which banks, NHS trusts and central government bodies already accept quantum-safe connections.

This fits [earlier research](https://arxiv.org/abs/2307.00523), which found that quantum computers best suit problems with
little data and very large savings in steps.

## How far to trust this

- **Measured:** the ordinary database, on made-up tables of up to 100 million rows.
- **Simulated:** the quantum methods, on tables of up to 32 rows and queries that combine up to five tables. No quantum
  hardware was used.
- **Estimated:** every quantum time, and every result for a trillion rows. A better method could change these.
- **Taken from others:** how long UK records are kept, and when experts think encryption could be broken.

Reviews found mistakes in both directions, now fixed. We first estimated 14 years to find one row, not 8.2 days
([#38](https://github.com/ctsquire/quantum-reality-checks/pull/38)). We also undercounted quantum's work to estimate
a share ([#39](https://github.com/ctsquire/quantum-reality-checks/pull/39)), and charged its search for the smallest value
about eight times too many steps ([#51](https://github.com/ctsquire/quantum-reality-checks/pull/51)). A separate check
rebuilt most results and compared the pages with their sources
([#20](https://github.com/ctsquire/quantum-reality-checks/issues/20)). The problems it found are fixed.

## How this is built

Every experiment follows these rules:

1. **Nothing is "done" until it has run.** All code runs on GitHub's computers (GitHub
   Actions), and every result links to a run that produced or rebuilt it.
2. **Tests come with the code, not after it.** Quantum operations have tests in Q#, Microsoft's
   quantum language, or in Python if they only count costs. All Python has tests and passes
   `mypy --strict`, `ruff check` and `ruff format --check`. CI, the automatic checks on each pull
   request, fails if any test is skipped or no Q# tests are found.
3. **Plain English first.** Each experiment's README starts with why it matters, explains every
   technical term the first time it appears, and keeps the maths further down.
4. **Honest limits.** Each experiment says what is simplified, what is assumed and what doesn't
   scale. No speed-up is claimed unless the numbers show it. Where experts have already reached
   the same conclusion, they are cited.
5. **Original, not a tutorial.** Small examples are only for testing. The point is the comparison
   at realistic sizes.
6. **Pinned versions.** Package versions are pinned. Every result made with Microsoft's
   Quantum Development Kit (QDK) records its version and any resource-estimator API used.

Work is tracked in [the issues](https://github.com/ctsquire/quantum-reality-checks/issues). Each has
a branch (`issue-<number>-<short-name>`) and a pull request linking the passing run.

### Key sources

- Hoefler, Häner & Troyer (2023), *Disentangling hype from practicality*, CACM. [arXiv:2307.00523](https://arxiv.org/abs/2307.00523)
- Babbush et al. (2021), *Focus beyond quadratic speedups for error-corrected quantum advantage*, PRX Quantum. [arXiv:2011.04149](https://arxiv.org/abs/2011.04149)
- Jaques & Rattew, *QRAM: a survey and critique*, Quantum (2025). [arXiv:2305.10310](https://arxiv.org/abs/2305.10310)
- Krol et al. (2024), *Assessing the requirements for industry relevant quantum computation*. [arXiv:2408.02587](https://arxiv.org/abs/2408.02587)
- Chen et al. (2026), *Qute: towards quantum-native database*. [arXiv:2602.14699](https://arxiv.org/abs/2602.14699)
- Zhang et al. (2026), *QuarkDB: a hybrid database system for quantum data management*. [arXiv:2611.20807](https://arxiv.org/abs/2611.20807)
- Gidney (2025), *How to factor 2048 bit RSA integers with less than a million noisy qubits*. [arXiv:2505.15917](https://arxiv.org/abs/2505.15917)
- Beverland et al. (2022), *Assessing requirements to scale to practical quantum advantage*: the method behind the QDK resource estimator. [arXiv:2211.07629](https://arxiv.org/abs/2211.07629)
- Mosca & Piani (2026), [*Quantum Threat Timeline Report 2025*](https://globalriskinstitute.org/mp-files/pdf-quantum-threat-timeline-report-2025.pdf/), Global Risk Institute: the source of every chance in the UK answer.
- NCSC (2025), [*Timelines for migration to post-quantum cryptography*](https://www.ncsc.gov.uk/guidance/pqc-migration-timelines)
- Schönberger, Scherzinger & Mauerer (2023), *Ready to leap (by co-design)? Join order optimisation on quantum hardware*, SIGMOD.
