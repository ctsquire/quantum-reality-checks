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
sin²θ, a circuit with *k* Grover steps gives a good result with probability sin²((2k + 1)θ). Larger
*k* magnifies small differences in θ. Each round picks the largest *k* that leaves only one
possible answer, takes up to 100 shots and narrows the range using exact (Clopper–Pearson) binomial
limits. One shot with *k* steps counts as 2k + 1 reads, because every step runs the state
preparation once forwards and once backwards.

On a log-log plot the cost has a slope of −0.96 against precision. The ideal is −1, and a random
sample has −2.

### Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/amplitude_estimation_accuracy.py
python -m pytest tests/test_amplitude_estimation.py tests/test_qsharp.py -v -rA
```
