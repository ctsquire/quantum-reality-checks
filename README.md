# quantum-reality-checks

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
| Would quantum search speed up SQL queries on a data warehouse? | *In progress* | `experiments/data-warehouse/` |
| Can quantum estimate a KPI to ±1% with fewer reads than sampling? | *In progress* | `experiments/kpi-sampling/` |
| When does UK data need to be protected against future quantum attacks? | *In progress* | `experiments/uk-quantum-safe/` |
| Can a quantum optimiser choose better query plans than a real database? | *In progress* | `experiments/query-optimiser/` |
