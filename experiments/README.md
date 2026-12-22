# Experiments

Each experiment gets its own folder here, named after its question (for example
`data-warehouse/`). Each folder holds:

- a `README.md` in plain English: why the question matters, what was done, what the numbers
  show, and the honest limits, with every technical term explained the first time it appears;
- the committed results (CSV tables and PNG charts), each traceable to a GitHub Actions run that
  produced or rebuilt it. Tables made with the QDK, Microsoft's quantum toolkit, record its version.

The code lives elsewhere: Python in `src/reality_checks/<experiment>/`, Q# in `quantum/<experiment>/`.
