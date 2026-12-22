# Published attack estimates on the same hardware

**Put on the same hardware, designs that look 80 times apart in qubits turn out to be the same
calculation. Breaking an elliptic curve key is also a much smaller job than breaking an RSA key.**

Papers disagree widely about how big a quantum computer would need to be to break today's
encryption. One RSA-2048 design needs 11,000 physical qubits and about 120 years. Another needs
900,000 and 5 days. Each paper assumes different hardware, so those numbers cannot be compared.

Here we take only the size of each calculation from the papers and work out the hardware again, with
the same assumptions for all of them. On one common machine model (fast gates, 1 error in 1,000
operations):

- **Those two RSA designs become identical:** 6.6 million physical qubits and 2.8 days. They run the
  same calculation. The difference comes from the hardware, error correction and layout each paper
  assumes, not from the calculation itself.
- **Newer RSA methods save qubits.** The 2019 design needs 25 million physical qubits and the 2025
  one 6.6 million, on the same hardware.
- **Elliptic curves need less.** The smallest elliptic curve design needs 4.2 million physical qubits
  and 49 minutes a run. The quickest single run for RSA takes 1.2 days.
- **The choice of hardware matters even more.** The same RSA calculation takes anything from 11 hours
  to 11 years across the eight machine models.

**No machine close to this size exists, and this does not say when one will.** Nothing here breaks
any encryption: it is arithmetic on totals that are already published.

[Every estimate](../results/common-hardware.csv) · [Rows left out](../results/common-hardware-skipped.csv) ·
[Check against the 2019 paper](../results/common-hardware-check.csv) ·
[GitHub Actions run that reproduced all three](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51156164065) ·
[The published numbers](../data/README.md#attack_costscsv)

## Words used here

- **RSA-2048** and **256-bit elliptic curves** (ECC-256) are the two common kinds of encryption key.
- A **physical qubit** is a real, error-prone device. A **logical qubit** is a reliable one built from
  many physical ones. **Error correction** is how it is built, and the **code distance** says how much
  protection it has: a higher number needs more physical qubits.
- **Toffoli** and **T** gates are the costly steps. A **CCZ** gate is a Toffoli gate without two cheap
  gates around it.
- **T states** are the ingredients for costly gates. They are made in **factories**, areas of the
  machine set aside for the job.

## What is new and what is not

**The method is not ours. It is an established Microsoft one.** Its Quantum Development Kit (QDK) has
an operation called
[`AccountForEstimates`](https://learn.microsoft.com/en-us/qsharp/api/qsharp-lang/std.resourceestimation/accountforestimates),
made for sizing work that was counted somewhere else. The model behind the estimator is described in
[Beverland and others, 2022](https://arxiv.org/abs/2211.07629). The logical totals belong to the
papers.

The original part is the comparison: every usable estimate in [our dataset](../data/README.md) on the
same eight machine models, next to what each paper said. It supports the
[UK migration timeline](https://github.com/ctsquire/quantum-reality-checks/issues/15), where elliptic
curves are assumed to fall at the same time as RSA. These results suggest they would not fall later.

## Results on one machine model

The "common" columns all use fast gates (50 nanoseconds), 1 error in 1,000 operations and a surface
code, the most studied kind of error correction. **Compare the common columns within one table, and
never between tables**, because each table's times cover a different amount of work.

### RSA-2048, one run

| Paper and design | Logical qubits | Costly gates | Paper: physical qubits | Paper: time | Common: physical qubits | Common: time |
| --- | --- | --- | --- | --- | --- | --- |
| Gidney and Ekerå 2019, parallel construction | 6,189 | 2.7 billion Toffoli+T/2 | 20 million | 7.4 hours (with failed runs) | 25 million | 1.2 days |
| Cain and others 2026, time-efficient | 6,144 | 5.3 billion Toffoli | 100,000 | 97 days (basis not stated) | 28 million | 2.4 days |

### RSA-2048, average total including failed runs

These papers count the gates for every attempt it takes on average, about 9 in this design.

| Paper and design | Logical qubits | Costly gates | Paper: physical qubits | Paper: time | Common: physical qubits | Common: time |
| --- | --- | --- | --- | --- | --- | --- |
| Gidney 2025, under one million qubits | 1,399 | 6.5 billion Toffoli | 900,000 | 5 days (with failed runs) | 6.6 million | 2.8 days |
| Cain and others 2026, space-efficient | 1,399 | 6.5 billion Toffoli | 11,000 | 120 years (basis not stated) | 6.6 million | 2.8 days |
| Cain and others 2026, balanced | 1,399 | 6.5 billion Toffoli | 13,000 | 27 years (basis not stated) | 6.6 million | 2.8 days |

### ECC-256, one run

| Paper and design | Logical qubits | Costly gates | Paper: physical qubits | Paper: time | Common: physical qubits | Common: time |
| --- | --- | --- | --- | --- | --- | --- |
| Cain and others 2026, space-efficient (secp256k1) | 1,200 | 90 million Toffoli | 9,700 | 2.7 years (basis not stated) | 4.2 million | 49 minutes |
| Cain and others 2026, balanced (secp256k1) | 1,200 | 90 million Toffoli | 12,000 | 260 days (basis not stated) | 4.2 million | 49 minutes |
| Cain and others 2026, time-efficient (secp256k1) | 1,450 | 70 million Toffoli | 26,000 | 10 days (basis not stated) | 5 million | 38 minutes |
| Roetteler and others 2017, simulated circuit (P-256) | 2,330 | 126 billion Toffoli | not given | not given | 13 million | 61 days |
| Häner and others 2020, fewest qubits (P-256) | 2,124 | 7.39 billion T | not given | not given | 9.1 million | 1.1 days |
| Häner and others 2020, fewest T gates (P-256) | 2,619 | 2.32 billion T | not given | not given | 9.8 million | 7.5 hours |
| Häner and others 2020, lowest depth (P-256) | 2,871 | 5.76 billion T | not given | not given | 12 million | 20 hours |
| Litinski 2023, one key on its own (generic 256-bit) | 3,000 | 218 million Toffoli | not given | not given | 11 million | 2.1 hours |
| Gu and others 2025, grid layout with a faster adder (P-256) | 4,352 | 1.33 billion Toffoli | not given | not given | 18 million | 14 hours |
| Babbush and others 2026, fewer qubits (secp256k1) | 1,200 | 90 million Toffoli | under 500,000 | 23 minutes (one run) | 4.2 million | 49 minutes |
| Babbush and others 2026, fewer gates (secp256k1) | 1,450 | 70 million Toffoli | under 500,000 | 18 minutes (one run) | 5 million | 38 minutes |
| Schrottenloher 2026, 1208 qubits (secp256k1) | 1,208 | 72.4 million Toffoli | not given | not given | 4.2 million | 39 minutes |
| Schrottenloher 2026, 1462 qubits (secp256k1) | 1,462 | 57.6 million Toffoli | not given | not given | 5 million | 31 minutes |
| Schrottenloher 2026, 1208 qubits (generic 256-bit) | 1,208 | 106 million Toffoli | not given | not given | 4.2 million | 57 minutes |
| Schrottenloher 2026, 1462 qubits (generic 256-bit) | 1,462 | 84.4 million Toffoli | not given | not given | 5 million | 46 minutes |
| Häner and others 2026, trapped ions (secp256k1) | 1,450 | 40 million Toffoli | 19,000 | 26 days (one run) | 4.9 million | 22 minutes |

### ECC-256, one block only

Litinski's method has two halves, called blocks. The first can be reused for more keys. These rows
count one block, so **their times do not break a key.** For one key, use the "one key on its own" row
in the table above.

| Paper and design | Logical qubits | Costly gates | Paper: physical qubits | Paper: time | Common: physical qubits | Common: time |
| --- | --- | --- | --- | --- | --- | --- |
| Litinski 2023, grid layout, 1 microsecond cycle (generic 256-bit) | 3,000 | 109 million Toffoli | 9.4 million | 3.8 hours (average for each of many keys) | 11 million | 1.1 hours |
| Litinski 2023, grid layout, 1 millisecond cycle (generic 256-bit) | 3,000 | 109 million Toffoli | 9.4 million | 160 days (average for each of many keys) | 11 million | 1.1 hours |
| Litinski 2023, active-volume layout, 1 millisecond cycle (generic 256-bit) | 3,000 | 109 million Toffoli | 6.9 million | 16 hours (average for each of many keys) | 11 million | 1.1 hours |

"Under" means that the paper gives only an upper limit, for its gates as well as its qubits. So the
common results for those rows are upper limits too.

**A bigger number in the common columns does not mean the paper is wrong.** The common model leaves
out each paper's own improvements, such as denser error correction or doing many gates at once. That
is the point: it shows how much of each saving comes from the calculation and how much from the
hardware, error correction and layout.

## Does the machine model change the answer?

Two designs on all eight [shared machine models](../../shared/README.md#hardware-profiles): Gidney's
2025 design for RSA-2048 (average total) and Babbush and others' "fewer qubits" design for ECC-256
(one run).

| Hardware | RSA-2048: qubits | RSA-2048: time | ECC-256: qubits | ECC-256: time |
| --- | --- | --- | --- | --- |
| Slow gates, 1 error in 1,000 | 6 million | 11 years | 4 million | 51 days |
| Slow gates, 1 error in 10,000 | 1.4 million | 5.6 years | 920,000 | 24 days |
| Fast gates, 1 error in 1,000 | 6.6 million | 2.8 days | 4.2 million | 49 minutes |
| Fast gates, 1 error in 10,000 | 1.6 million | 1.4 days | 950,000 | 23 minutes |
| Majorana, 1 error in 10,000, surface code | 34 million | 12 days | 3.3 million | 3.5 hours |
| Majorana, 1 error in 10,000, Floquet code | 4 million | 1 day | 3 million | 18 minutes |
| Majorana, 1 error in 1,000,000, surface code | 810,000 | 5 days | 510,000 | 1.4 hours |
| Majorana, 1 error in 1,000,000, Floquet code | 1.1 million | 11 hours | 940,000 | 9.5 minutes |

## How each count was used

| Published count | Estimator input | Why |
|---|---|---|
| Toffoli | CCZ gates, one for one | The two differ only by cheap gates. The estimator charges four T states and three time steps for each. |
| T | T gates, one for one | Never converted to Toffolis. The estimator charges one T state and one time step for each. |
| Toffoli + T/2 | CCZ gates, one for one | The dataset has only the total, so it cannot be split. A unit of T/2 is really two T gates, which need fewer states and steps than one CCZ gate. The result can be slightly too high, never too low. |

- **Nothing else is filled in.** The papers' cheap gates, measurements and rotations are not in the
  dataset, so they are charged as zero.
- **The accepted chance that errors spoil the calculation is 1 in 1,000**, as in the other experiments.
  The papers mostly accept a higher chance and run again.
- **Average totals are sized as one long calculation.** That asks for slightly stronger error
  correction than several shorter runs would need.
- **Six rows are left out** because the dataset has no gate count for them, and for four of those no
  logical qubit count either: two from Gouzien and others, one from Zhou and others, and three from
  Webster and others.

## Does it agree with a paper that did the full sum?

The 2019 paper by [Gidney and Ekerå](https://arxiv.org/abs/1905.09749v3) works out the hardware in
detail: 20 million physical qubits and 5.1 hours for one run. (The 7.44 hours in the dataset includes
failed runs.) We gave the estimator the same assumptions: 1 error in 1,000 operations, 1 microsecond
for each round of error checking and a 31% chance that a run fails.

| How long each costly gate takes | Physical qubits | Against 20 million | Time for one run | Against 5.1 hours |
|---|---|---|---|---|
| The estimator's rule: three logical time steps, or 81 microseconds | 18.9 million | 5% lower | 60.75 hours | 12 times longer |
| The paper's reaction time: 10 microseconds | 22.7 million | 13% higher | 7.5 hours | 47% longer |

**The number of qubits agrees. The estimator's own time does not, by a factor of 12.** Both choose a
code distance of 27. Our stated tolerance is 15% for qubits in both lines, and 50% for time in the
second line only. We set those limits after seeing the results, so they guard against changes. They
are not a prediction that came true.

**Why the estimator is slower.** It does costly gates strictly one after another and waits three
logical time steps for each. The paper's additions wait only for the **reaction time**: how long it
takes to measure a qubit and act on the answer. The second line uses that rule. It needs 129 of the
estimator's T factories instead of 16 to keep up, which adds 3.8 million qubits.

**Why 47% is left.** The second line still does one gate at a time. The paper splits its additions into
two halves that run side by side (sections 2.10 and 2.11), so it spends less than one reaction time
on each gate. The number we take from the dataset does not say how much can be done at once.

## What this does and doesn't show

- **The common times are probably too long.** The check above gives 12 times for one design. The
  factor will differ for others, so do not divide every time by 12.
- **Ranking by time is only a guide.** A design that can do many gates at once gets no credit for it
  here. Häner and others' "lowest depth" design is built for that, yet here it takes longer than their
  "fewest T gates" design.
- **Every design is charged for a surface or Floquet code.** Several papers get their low qubit counts
  from newer codes that these models do not include.
- **T-count and Toffoli rows were counted differently by their authors.** Putting both through the
  estimator brings them closer, but papers may also differ in what they include.
- **It says nothing about dates**, or whether such machines will be built.
- The estimator (`qdk.estimator`) is marked as deprecated. The version is pinned and is in every row.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python scripts/common_hardware.py
python -m pytest tests/test_uk_common_hardware.py tests/test_qsharp.py -v -rA
```
