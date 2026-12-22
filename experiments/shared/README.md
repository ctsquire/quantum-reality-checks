# Shared building blocks: do they work as promised?

Several experiments use the same quantum methods. The checks for those methods live here.

## Amplitude estimation

**Amplitude estimation** is a quantum way to estimate a share, such as "what fraction of rows
match this filter?". Two experiments depend on it, so it was tested first on shares whose true
value is known: 10%, 30%, 50% and 90%.

- **Is it right as often as it says?** Each run gives a **95% confidence interval**: a range that
  should contain the true value in at least 95% of runs. It did so in 795 of 800 simulated runs.
- **How does the cost grow?** Making the answer 10 times finer needs about 100 times as many rows
  from a random sample. Here, going 25 times finer (±5 to ±0.2 percentage points) took about 23
  times as many reads. A random sample would have needed 625 times as many.

![Reads needed at each precision](results/amplitude-estimation.png)

The lines are averages over the four shares. At ±1 point and finer, amplitude estimation needed
fewer reads for every share. Random sampling needed fewer at ±2 points for the 10% and 90%
shares, and at ±5 points for every share except 50%.
[Full results](results/amplitude-estimation.csv) ·
[GitHub Actions run that reproduced them](https://github.com/ctsquire/quantum-reality-checks/actions/runs/50964546297)

### What this does and doesn't show

- It counts **reads**, not time. [Quantum operations are expected to be far slower than ordinary
  ones](https://arxiv.org/abs/2307.00523), and here each
  quantum read must also be able to reach every row in the table. The experiments that use this
  method work out those costs.
- The simulated circuit is one qubit with a known answer and no hardware errors.
- The random-sample line comes from the standard sample-size formula, not from a simulation.
- The method can look at a growing set of measurements several times before moving on, which its
  confidence calculation does not strictly allow for. That is why the success rate was measured.

### For those who want the maths

The method is Iterative Amplitude Estimation
([Grinko, Gacon, Zoufal & Woerner, 2021](https://arxiv.org/abs/1912.05559)). If the true share is
sin²θ, a circuit with *k* **Grover steps** (repeats that each make a matching row more likely to be
measured) gives a good result with probability sin²((2k + 1)θ). Larger *k* magnifies small
differences in θ. Each round picks the largest *k* that leaves only one possible answer, takes up to
100 **shots** (runs of the circuit) and narrows the range using exact (Clopper–Pearson) binomial
limits. One shot with *k* steps counts as 2k + 1 reads, because every step runs the state
preparation once forwards and once backwards.

On a **log-log plot**, where each step along either side multiplies by the same amount, the cost has
a slope of −0.96 against precision. The ideal is −1, and a random sample has −2.

### Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/amplitude_estimation_accuracy.py
python -m pytest tests/test_amplitude_estimation.py tests/test_qsharp.py -v -rA
```

## How long would it take on real hardware?

A simulator says whether a quantum method works, not how long it would take. For that, this repo
counts the operations and passes them to the resource estimator in Microsoft's Quantum Development
Kit (QDK). It adds **error correction**: combining many unreliable *physical* qubits into one
reliable *logical* qubit. The chart shows the method on a simple search for one row in a table.

![Time to search a table, with free and paid-for reads](results/resource-estimates.png)

**This is a worked example, not a result.** The dashed line assumes an ordinary computer that
checks one billion rows a second. The [data-warehouse comparison](../data-warehouse/README.md) uses a
measured speed and a full filter instead. [Full results](results/resource-estimates.csv) ·
[GitHub Actions run that reproduced them](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51156164065)

The left panel charges almost nothing for reading the table. The right panel charges for the
circuit that really reads it. A dot marks the **break-even point**, the table size from which the
quantum computer stays ahead. No dot means it never catches up in the range shown.

### Hardware profiles

The estimates cover the QDK's six built-in qubit types. Four use ordinary quantum gates: slow
(about 100 microseconds each) or fast (about 50 nanoseconds each), with one error in 1,000 or one
in 10,000 operations. Two are Majorana qubits, a design still in research. Each is protected by a
**surface code**, the most studied error-correction scheme. The Majorana types are also paired with
a **Floquet code**, which needs a type of measurement the other qubits do not offer.

The error rates in the chart cover most operations, but not **T gates**, the costly kind that
error correction must clean up. The QDK assumes T gates are more reliable than that on the slow
types (1 error in 1 million) and much less reliable on the Majorana types (1 in 20, or 1 in 100 on
the better type).
[Qubit types in the QDK source, version 1.35.0](https://github.com/microsoft/qdk/blob/v1.35.0/source/resource_estimator/src/system/modeling/physical_qubit.rs)

### Reaching a trillion rows

A circuit that really reads a trillion rows is too large to build, so the right panel works in
three steps:

1. Count one search step directly at 256 to 16,384 rows.
2. Find how each count grows. For this circuit the pattern matches every measured count exactly,
   and correctly predicts a table four times larger (65,536 rows).
3. Multiply by the number of steps, then estimate the hardware for the whole run. A longer run
   needs stronger error correction, so multiplying the time of one step would be too optimistic.

The left panel needs no pattern. A free read does not depend on the table's contents, so every size
is counted directly.

The estimator's clock overflows without warning after about 584 years. Long runs are therefore
estimated in equal batches that share the allowed chance of failure, and every runtime is checked
against the number of steps times the length of each step.

### What this does and doesn't show

- Break-even points are read off between table sizes that double each time, so they are approximate.
- The profiles are published assumptions about future hardware, not measurements of a machine.
- The accepted chance that a whole run fails is 1 in 1,000.
- The pattern for paid-for reads was checked up to 65,536 rows. Beyond that it is an extrapolation.
- **The right panel is not the best case for quantum.** It uses the QDK's standard table read,
  which visits rows one at a time. Other designs
  ([Low, Kliuchnikov & Schaeffer, 2018](https://arxiv.org/abs/1812.00954)) use extra qubits to read
  with far fewer costly gates. The [data-warehouse comparison](../data-warehouse/README.md) includes
  one of these, and a search that checks whole blocks of rows at once.
- The estimator (`qdk.estimator`) is marked as deprecated. Its replacement, `qdk.qre`, does not yet
  offer the Floquet code or these named profiles. The version is pinned and recorded in the CSV.

### Reproduce

```sh
python scripts/resource_estimate_example.py
python -m pytest tests/test_resource_estimates.py -v -rA
```
