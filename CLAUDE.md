# quantum-reality-checks: guide for anyone (human or Claude) working an issue

## What this repo is

A set of experiments asking one question: **does a quantum computer actually beat a classical
computer for a real data job, and if so, when?** Each experiment writes the quantum part in Q#,
tests it on a simulator, costs it at realistic sizes with the Microsoft QDK resource estimator
(including error-correction overhead), and compares it with a *measured* classical baseline.

Owner: Callum Squire (github.com/ctsquire), UK-based, background in BI, AI and data. The repo is a
public portfolio piece, so it must show original thinking, sound engineering and honesty.

| Folder | Question |
|---|---|
| `experiments/data-warehouse/` | Would Grover-style search, quantum MIN or quantum COUNT speed up SQL queries on a data warehouse? |
| `experiments/kpi-sampling/` | Can quantum amplitude estimation give a KPI to ±1% with fewer reads than classical sampling? |
| `experiments/uk-quantum-safe/` | When does UK data with long retention periods need to be quantum-safe? |
| `experiments/query-optimiser/` | Can a quantum optimiser (QAOA) choose join orders better than a real query planner? |
| `shared/` code | Data-loading circuit, amplitude estimation, resource-estimation sweeps, charts |

## How work is organised

**Follow the skill in [`.claude/skills/github-issue-workflow/SKILL.md`](.claude/skills/github-issue-workflow/SKILL.md).**
It covers every role (implementer, reviewer, fixer, issue writer) and the tool limits of cloud
sessions. In short:

- **One chat per issue.** Read the whole issue, including its "Depends on" list. Don't start an
  issue whose dependencies are still open unless it says you can.
- Branch name: `issue-<number>-<short-name>`. Open a pull request whose description says
  `Closes #<number>`, links the passing GitHub Actions run, and pastes the relevant test or
  results output.
- **Every PR gets an independent review** from a fresh session that didn't write the code,
  started as a one-off scheduled task. Reviews are posted as PR comments with a verdict line.
  There are at most two review/fix rounds before Callum decides.
- **Leave merging to Callum.**
- If you find more work, raise a new issue in the same self-contained style rather than widening
  the current one.

## Ground rules (from the owner; not optional)

1. **Run it before calling it done.** Q# must actually run on the simulator. The cloud chat sandbox
   usually can't `pip install` packages, so push the branch and let GitHub Actions run it, then read
   the logs (`gh run view <id> --log`) and quote the result in the PR. "Should work" is not done.
2. **Tests from the start**, written alongside the code, not afterwards:
   - a Q# `@Test()` for every quantum operation (run from Python via `qdk.test_utils.run_tests`),
   - pytest for all Python,
   - `mypy --strict`, `ruff check` and `ruff format --check` clean.
   CI fails if any test is skipped or if zero Q# tests are discovered.
3. **Plain English for readers.** Every README leads with *why it matters* in everyday words.
   Explain every technical term the first time it appears (or link to the glossary). Put maths
   and detail lower down. British English.
4. **Honesty.** State what is simplified, what doesn't scale and what is assumed. Never claim a
   speed-up the numbers don't show. Where experts already reached the same conclusion, say so and
   cite them; our contribution is the measured, reproducible, data-person's version.
5. **Original, not a tutorial.** Don't copy textbook demos. Small sizes are fine for testing, but
   the point of each experiment is the comparison at realistic sizes.
6. Pin package versions. The QDK resource estimator is moving from `qsharp.estimate` to the
   `qdk.qre` module, so record which API and version produced each result.

## Key sources (cite, don't copy)

- Hoefler, Häner, Troyer (2023), *Disentangling hype from practicality*, CACM. arXiv:2307.00523
- Babbush et al. (2021), *Focus beyond quadratic speedups for error-corrected quantum advantage*,
  PRX Quantum. arXiv:2011.04149
- Jaques & Rattew, *QRAM: a survey and critique*, Quantum (2025). arXiv:2305.10310
- Krol et al. (2024), *Assessing the requirements for industry relevant quantum computation*
  (Grover crossover with the QDK estimator). arXiv:2408.02587
- Chen et al. (2026), *Qute: towards quantum-native database*. arXiv:2602.14699
- Zhang et al. (2026), *QuarkDB: a hybrid database system for quantum data management*. arXiv:2611.20807
- Gidney (2025), *How to factor 2048 bit RSA integers with less than a million noisy qubits*. arXiv:2505.15917
- NCSC (2025), *Timelines for migration to post-quantum cryptography*.
  https://www.ncsc.gov.uk/guidance/pqc-migration-timelines
- Schönberger, Scherzinger, Mauerer, *Ready to leap (by co-design)? Join order optimisation on
  quantum hardware*, SIGMOD 2023
- Microsoft QDK docs: testing (`@Test()`), resource estimator. https://learn.microsoft.com/azure/quantum/
