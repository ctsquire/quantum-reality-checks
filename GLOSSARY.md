# Glossary

Plain meanings for the words used in this repo. Each entry uses only everyday words or words explained above
it, so you can also read it from top to bottom. The [front page](README.md) has the answers.

## Data and databases

- **Data warehouse**: the big database a company uses for its reports.
- **Query**: a question put to a database. **SQL** is the usual language for writing one.
- **`WHERE`, `MIN` and `COUNT`**: parts of an SQL query. `WHERE` keeps the rows that meet a condition, `MIN` finds
  the smallest value, and `COUNT` counts rows.
- **DuckDB**: a free database built for analysis. It is the ordinary rival we timed.
- **A trillion rows**: here this means 2^40, about 1.1 trillion.
- **Join**: matching rows from two tables, such as customers with their orders.
- **Query plan**: the steps a database chooses to answer a query. The part that chooses them is the **query
  planner**, also called the **query optimiser**.
- **Cardinality**: the number of rows that a step of a plan produces. The planner has to estimate it.
- **Join order**: the order in which tables are joined. The answer is the same in any order, but the amount of
  work is not.
- **Left-deep order**: a join order that starts with two tables and then adds one table at a time.
- **Dynamic programming**: a way to find the best join order without trying each one. It works out the best way to
  join each small group of tables, then builds on those. We also call it **exact search**.
- **C_out**: a score for a join order. It adds up the rows that every join produces, and lower is better.
- **TPC-H**: a standard set of made-up tables and queries for testing databases.

## Estimates and samples

- **KPI** (key performance indicator): a figure a business tracks.
- **Conversion rate**: the share of website visits that end in a sale.
- **Percentage point**: the unit for a gap between two percentages. From 12% to 13% is 1 point.
- **Random sample**: some rows picked by chance and used to estimate a figure for the whole table. **Block sampling**
  is a quick kind that picks whole blocks of neighbouring rows, so it needs rows in random order.
- **Standard error**: how far a sample's answer typically lands from the truth.
- **95% confidence interval**: a range built so that it contains the true figure about 95% of the time.

## Quantum basics

- **Qubit**: the quantum version of a bit. It can be in a mix of 0 and 1.
- **Superposition**: that mix. A group of qubits can hold a mix of every row number at once.
- **Measuring**: looking at qubits. It gives only one of the values in the mix, and the mix is lost.
- **Gate**: one operation on qubits. A **circuit** is a list of gates to run in order.
- **Shot**: one run of a circuit, ending in one measurement.
- **Simulator**: an ordinary program that imitates a quantum computer. It only copes with small problems.
- **Q#**: Microsoft's language for writing quantum programs. The **QDK** (Quantum Development Kit) is the set of
  tools that runs them.

## Quantum methods

- **Oracle**: the part of a quantum search that marks the rows that match.
- **Grover search**: a quantum way to find a row. Each step uses the oracle and makes a matching row more likely
  to be the one you measure.
- **Grover-sized saving** (also called a **quadratic speed-up**): the kind of saving Grover search gives. A
  table 100 times bigger needs only about 10 times as many steps.
- **Amplitude estimation**: a quantum way to estimate a share, such as how many rows match. It uses the same
  kind of step as Grover search.
- **QUBO**: a problem written as yes/no choices with a score to make as low as possible. The score may only use
  single choices and pairs of choices.
- **Heuristic**: a rule of thumb. It often helps, but does not promise the best answer.
- **QAOA** (Quantum Approximate Optimisation Algorithm): a quantum method that tries to make good answers to a
  QUBO more likely to be measured. It is a heuristic.
- **Layer** and **angles**: a layer is one repeat of QAOA's basic step. Its angles are two settings that an
  ordinary computer has to find by trial and error.
- **Valid order**: a set of yes/no choices that describes a real join order. QAOA can also give answers that do
  not.

## What a quantum computer would cost

- **Physical qubit**: a real qubit in a machine. It makes mistakes.
- **Error correction**: grouping many physical qubits so that mistakes can be spotted and fixed. It makes
  everything slower.
- **Logical qubit**: one dependable qubit made from such a group.
- **Surface code** and **Floquet code**: two recipes for error correction.
- **T gate** and **Toffoli gate**: kinds of gate that are especially costly to protect from errors. They are often
  counted to show how big a calculation is.
- **Hardware model** (or **profile**): a set of assumptions about a future machine, such as how fast its gates are
  and how often they go wrong. We use eight.
- **Fast gates** and **slow gates**: in our hardware models, a fast gate takes about 50 billionths of a second and
  a slow one about 100 millionths.
- **Majorana**: a kind of qubit still being developed.
- **Resource estimator**: a Microsoft tool that works out how many qubits and how much time a quantum program would
  need on a given hardware model.
- **Break-even**: the table size from which quantum stays faster than the ordinary method.

## Reading a table into a quantum computer

- **Data loading**: getting the table's values into the quantum computer. In the methods here, it happens again in
  every step.
- **Real reads** and **free reads**: real reads charge for data loading. Free reads pretend it costs nothing, to
  show the best that quantum could hope for.
- **Row by row**: the simplest real read, which visits rows one at a time.
- **Select-swap**: a faster real read. It loads a block of rows and moves the wanted one to the front, which takes
  more qubits.
- **Block search**: a way to search with fewer reads. It checks a whole block of rows at once and looks for the
  right block.
- **QRAM**: a proposed memory that would make data loading quick. A
  [survey](https://arxiv.org/abs/2305.10310) finds a cheap version for large tables unlikely with today's proposals.

## Encryption

- **Encryption**: scrambling data so that only someone with the right key can read it.
- **Public-key cryptography**: encryption where one key is shared openly and a matching one stays private. Most data
  sent over the internet relies on it.
- **RSA** and **elliptic curve**: the two common kinds of public-key cryptography. Each rests on a calculation
  that would take an ordinary computer far too long.
- **Cryptographically relevant quantum computer**: one big and reliable enough to break RSA or elliptic curve keys.
  None is known to exist. We also call it a **code-breaking machine**.
- **Harvest now, decrypt later**: copying scrambled data today and keeping it until such a machine can read it.
- **Post-quantum cryptography**: encryption that runs on ordinary computers and is designed to resist quantum ones.
- **Migration**: moving an organisation's systems to post-quantum cryptography.
- **Mosca's inequality**: a simple test. Data is exposed if the years it must stay secret, plus the years until
  migration finishes, come to more than the years until a code-breaking machine exists.
- **NCSC** (National Cyber Security Centre): the UK government's cyber security adviser.

## How the work is checked

- **GitHub Actions**: a service that runs code on GitHub's computers. We use it to test our programs and to time
  the ordinary ones.
- **CI** (continuous integration): automatic checks that run in GitHub Actions on each proposed change, called a
  pull request, before it is accepted.
