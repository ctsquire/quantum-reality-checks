# quantum-reality-checks

[![CI](https://github.com/ctsquire/quantum-reality-checks/actions/workflows/ci.yml/badge.svg)](https://github.com/ctsquire/quantum-reality-checks/actions/workflows/ci.yml)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-blue)](https://mypy.readthedocs.io/en/stable/command_line.html#cmdoption-mypy-strict)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

**Does a quantum computer actually beat an ordinary computer for real data jobs, and if so, when?**

Quantum computing is often described as a way to make everything faster, including searching
databases. This repo checks that claim for specific, everyday data tasks. Each experiment builds
the quantum method in code, tests it on a simulated quantum computer, works out what it would cost
on realistic future hardware, and compares it with a measured result from an ordinary computer.

> 🚧 **Work in progress.** The experiments below are being built in the open. Progress is tracked in
> [the issues](https://github.com/ctsquire/quantum-reality-checks/issues). No answers are claimed
> until the code has run and the numbers are in.

| Question | Short answer | Details |
|---|---|---|
| Would quantum search speed up SQL queries on a data warehouse? | **Not at any size we tested, for finding a row or the smallest value.** On a trillion rows, the best quantum method we tried would take about 8.2 days to find one row, on hardware that does not exist yet. An ordinary database would take 5.5 to 9.4 minutes. Free table reads would change that. Counting is different, but a random sample is still quicker. | [experiments/data-warehouse](experiments/data-warehouse/README.md) |
| Can quantum estimate a KPI to ±1% with fewer reads than sampling? | *In progress* | `experiments/kpi-sampling/` |
| When does UK data need to be protected against future quantum attacks? | For records that must stay secret for decades, probably already. Going by experts' average answers, there is at least an 81% chance that a code-breaking quantum computer arrives within 30 years of the start of 2027, and a 5% to 49% chance within 6. Many records must be kept longer than their official period suggests, because the clock starts later. Nobody knows the date. | [`experiments/uk-quantum-safe/`](experiments/uk-quantum-safe/README.md) |
| Can a quantum optimiser choose better query plans than a real database? | *In progress* | `experiments/query-optimiser/` |

## How this is built

Every experiment follows the same rules, so the results can be trusted and re-run:

1. **Nothing is "done" until it has run.** The quantum code runs on a simulator in GitHub Actions,
   and every result links to the run that produced it.
2. **Tests come with the code, not after it.** Every quantum operation has its own Q# test
   (`@Test()`, run from Python with `qdk.test_utils.run_tests`). All Python has pytest tests and
   passes `mypy --strict`, `ruff check` and `ruff format --check`. CI fails if any test is skipped
   or if no Q# tests are found.
3. **Plain English first.** Each experiment's README starts with why it matters, explains every
   technical term the first time it appears, and keeps the maths further down.
4. **Honest limits.** Each experiment says what is simplified, what is assumed and what doesn't
   scale. No speed-up is claimed unless the numbers show it. Where experts have already reached
   the same conclusion, they are cited.
5. **Original, not a tutorial.** Small examples are only for testing. The point is the comparison
   at realistic sizes.
6. **Pinned versions.** Package versions are pinned, and every result records which version of
   the Microsoft Quantum Development Kit (QDK) and which resource-estimator API produced it.

Work is tracked in [the issues](https://github.com/ctsquire/quantum-reality-checks/issues): one
issue per piece of work, one branch per issue (`issue-<number>-<short-name>`), and a pull request
that links the passing run.

### Key sources

- Hoefler, Häner & Troyer (2023), *Disentangling hype from practicality*, CACM. [arXiv:2307.00523](https://arxiv.org/abs/2307.00523)
- Babbush et al. (2021), *Focus beyond quadratic speedups for error-corrected quantum advantage*, PRX Quantum. [arXiv:2011.04149](https://arxiv.org/abs/2011.04149)
- Jaques & Rattew, *QRAM: a survey and critique*, Quantum (2025). [arXiv:2305.10310](https://arxiv.org/abs/2305.10310)
- Krol et al. (2024), *Assessing the requirements for industry relevant quantum computation*. [arXiv:2408.02587](https://arxiv.org/abs/2408.02587)
- Chen et al. (2026), *Qute: towards quantum-native database*. [arXiv:2602.14699](https://arxiv.org/abs/2602.14699)
- Zhang et al. (2026), *QuarkDB: a hybrid database system for quantum data management*. [arXiv:2611.20807](https://arxiv.org/abs/2611.20807)
- Gidney (2025), *How to factor 2048 bit RSA integers with less than a million noisy qubits*. [arXiv:2505.15917](https://arxiv.org/abs/2505.15917)
- Beverland et al. (2022), *Assessing requirements to scale to practical quantum advantage*: the method behind the QDK resource estimator. [arXiv:2211.07629](https://arxiv.org/abs/2211.07629)
- NCSC (2025), [*Timelines for migration to post-quantum cryptography*](https://www.ncsc.gov.uk/guidance/pqc-migration-timelines)
- Schönberger, Scherzinger & Mauerer (2023), *Ready to leap (by co-design)? Join order optimisation on quantum hardware*, SIGMOD.
