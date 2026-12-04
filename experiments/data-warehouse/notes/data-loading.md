# What does one table read cost?

A search has to read the value at a row before it can check a filter. Here the table is
fixed when the circuit is built. The row number can be in a **superposition**, so one
circuit must give the right value for every row present in that quantum state. Measuring
the output still gives only one value.

For the eight-bit tables in this experiment, doubling the row count roughly doubled the
work of one read. At 16 rows the circuit used the equivalent of 56 T gates. At 4,096
rows it used 16,376. A **T gate** is a quantum operation that can be expensive to run with
error correction. A search that makes fewer reads must still pay this cost on every read.
[Full results](../results/data-loading.csv) · [GitHub Actions run that regenerated the table](https://github.com/ctsquire/quantum-reality-checks/actions/runs/47393890659)

## Two ways to count a read

- **Costed.** The Q# operation `LoadTable` uses the QDK's unary-iteration circuit. It visits
  the row addresses in order, reuses the part of the address they have in common, and
  copies each word only on the matching branch. Its inverse clears the loaded value when
  the caller has finished using it. [QDK implementation](https://learn.microsoft.com/en-us/qsharp/api/qsharp-lang/std.tablelookup/select)
  · [Babbush et al., unary iteration and quantum read-only memory](https://arxiv.org/abs/1805.03662)
- **Free loading.** `LoadTableFree` asks the estimator to charge a single logical measurement
  step and zero T gates per read, whatever the table size. Both versions reserve space for
  the address and the answer. This is a hypothetical memory model for comparing estimates.
  Use the costed circuit to simulate values. [QDK cost declarations](https://learn.microsoft.com/en-us/qsharp/api/qsharp-lang/std.resourceestimation/accountforestimates)

## How to read the counts

The CSV covers one forward read. The estimator records each temporary two-bit AND (both
address conditions must hold) as a three-qubit gate called CCZ. The circuit builds each
temporary AND with four T gates and erases it using a measurement. The column
`t_equivalent` therefore adds four times `ccz_gates` to the literal `t_gates` count.
The free model's one assumed measurement is recorded in `measurements`.
[Babbush et al., Fig. 4](https://arxiv.org/abs/1805.03662)

Values are unsigned integers. Both registers put the least significant bit first.
For a partially filled table the unused addresses read zero. A one-row table needs no
address qubits. The simulator wrapper accepts only addresses inside the supplied table.

These counts exclude preparing the query, undoing the lookup and running the rest of the search.
They measure logical operations before choosing hardware or an error-correction scheme.
Other memory designs make different assumptions about speed and the equipment required.
[Jaques and Rattew, *QRAM: A Survey and Critique*](https://arxiv.org/abs/2305.10310)

## Reproduce

From the repository root, install the pinned dependencies and regenerate the CSV.
The test reruns both models at every size and compares each field with the committed file.

```sh
python -m pip install -e ".[dev]"
python scripts/data_loading_estimates.py
python -m pytest tests/test_data_loading.py tests/test_qsharp.py -v -rA
```
