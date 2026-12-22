# Evidence for the UK quantum-safe experiment

A large enough quantum computer could break the encryption that protects most data today. Someone
could also copy encrypted data now and read it later, once such a computer exists. So the question
for any UK organisation is: does this data need to stay secret for longer than the encryption will
last?

These four tables hold the published numbers needed to answer that:

| File | What it holds | Rows |
|---|---|---|
| `attack_costs.csv` | How big a quantum computer would need to be, and how long it would take | 30 |
| `expert_timelines.csv` | When experts think one might exist | 10 |
| `uk_retention.csv` | How long UK organisations keep different kinds of data | 36 |
| `uk_milestones.csv` | When organisations have been told to switch to safer encryption | 8 |

**This is not security or legal advice.** It is a research dataset. Check the linked source, and
take proper advice, before deciding how to protect data or when to delete it.

We opened every source on 22 December 2026. Most values are printed in the linked page or paper. The
exceptions are labelled:

- A few numbers are our own arithmetic or unit conversion, and the row says so.
- For some NHS rows, the length is on the linked page but the rule for when the clock starts is on
  another page of the same guide. `source_location` names it. The main one is
  [Appendix II: Retention schedule](https://digital.nhs.uk/data-and-information/information-governance/guidance/records-management-code-of-practice/appendix-ii).

A blank means the source does not give the value or we could not confirm it. We never fill a blank
with a guess.

## Load the tables

From the top folder of the repository, once the package is installed:

```python
from pathlib import Path
from reality_checks.uk_quantum_safe.evidence import load_retention

records = load_retention(Path("experiments/uk-quantum-safe/data/uk_retention.csv"))
```

The loader stops with an error if a row has no source, a bad link or date, a number with a unit
stuck to it, a number far outside a sensible range, or a category it does not know. It cannot spot
a wrong number that still looks reasonable. So the tests also compare the main numbers with a second
copy, typed from the sources. The tests do not go online, so they cannot tell you if a linked page
has since moved or changed.

## Columns in every table

| Column | Meaning |
|---|---|
| `id` | A short, unique name for the row |
| `source_title` | The paper, law or page the values came from |
| `source_url` | Link to it. Paper links point to the exact version we read |
| `source_location` | The table, section or page that holds the value |
| `accessed` | The day we opened it (year-month-day) |
| `assumptions` | What has to be true for the value to apply |
| `notes` | Anything else a reader should know, such as rounding or a conflict within the source |

## `attack_costs.csv`

Each row is one published estimate for breaking one of two widely used kinds of encryption key.

Terms used below:

- A **qubit** is the quantum version of a bit. A **physical qubit** is a real, error-prone device. A
  **logical qubit** is a reliable one, built from many physical qubits.
- An **error-correcting code** is the recipe for building logical qubits from physical ones.
- **Toffoli** and **T** gates are the slow, expensive steps in these calculations, so papers count
  them to measure the work. One Toffoli gate costs about four T gates with the best-known method
  and seven with the textbook one. **Never compare a T count with a Toffoli count directly.**

| Column | Meaning |
|---|---|
| `target` | `RSA-2048` (a 2048-bit RSA key) or `ECC-256` (a 256-bit elliptic curve key, which is shorter but common on the web and in cryptocurrencies) |
| `curve` | Which elliptic curve: `P-256` (used widely on the web), `secp256k1` (used by Bitcoin) or `generic 256-bit`. Blank for RSA |
| `variant` | Which of the paper's designs this row describes |
| `year` | The year the paper first appeared |
| `estimate_level` | `logical_only`: counts perfect qubits and stops there. `physical`: includes error correction, real devices and time |
| `logical_qubits` | Logical qubits the calculation itself needs, without the extra space for moving data around |
| `logical_qubits_basis` | `algorithm`: given by the paper. `algorithm_derived`: we worked it out from the paper's formula |
| `gate_count` | Number of expensive gates, as a plain number |
| `gate_type` | What was counted: `Toffoli`, `T`, or `Toffoli+T/2` (Toffoli gates plus half the T gates, a mix used by one paper) |
| `gate_count_as_stated` | The gate count as the paper writes it, such as `2^26.11` |
| `gate_count_basis` | `per_run`: for one full attempt. `expected`: the average total, including failed attempts. `per_block`: for one half of the calculation only (see below) |
| `physical_qubits` | Real devices needed |
| `counts_bound` | `estimate`, or `upper_bound` if the paper only says "fewer than" for its qubit and gate counts |
| `runtime_hours` | Time to break one key, in hours |
| `runtime_as_stated` | The time as the paper gives it, before we converted it to hours |
| `runtime_basis` | `per_run`, `expected` (includes failed attempts), `average_many_keys` (see below) or `not_stated` |
| `runtime_bound` | `estimate`, or `upper_bound` if the paper only says "within" a time |
| `physical_error_rate` | Chance that one physical operation goes wrong, as a fraction: `0.001` is 1 in 1,000 |
| `cycle_time_us` | Time for one round of error checking, in microseconds (millionths of a second) |
| `reaction_time_us` | Time to measure a qubit and act on the result, in microseconds |
| `error_correcting_code` | The error-correcting code assumed |
| `hardware` | The kind of machine assumed. `nearest_neighbour_grid` and `long_range_links` describe how qubits connect when the paper does not tie itself to one technology |

Four things to watch:

- **These are designs, not machines.** Nobody has built a quantum computer near this size. Newer
  papers mostly look cheaper because they assume cleverer codes or hardware that is harder to build.
- **Do not rank rows by qubits alone.** A row with 10,000 qubits can take over a century, and a row
  with 20 million can take hours.
- **Litinski's machine rows are not for a single key.** His method runs in two halves, or blocks. The
  first can be reused to attack more keys on the same curve. Those rows give the gates for one block
  and the average time per key when many are attacked. For one key on its own, use
  `litinski-2023-ecc256-single-key`.
- **Most papers from 2025 and 2026 are preprints**, meaning other experts may not have formally
  checked them yet.

**To compare these rows fairly**, see [the same estimates on common
hardware](../notes/common-hardware.md). It takes only the logical qubits and gate counts from this
table and works out the physical qubits and time again on the same machine models. That reuses an
established Microsoft method, the QDK resource estimator's `AccountForEstimates`. The comparison is
ours.

## `expert_timelines.csv`

These come from one survey of 26 experts: the Global Risk Institute's *Quantum Threat Timeline
Report 2025*. It is the seventh yearly edition, and its report is dated March 2026. It was the
newest we could find.

Experts picked a band, such as "about 50%" or "more than 70%", instead of an exact chance. The
report turns the bands into averages twice, using the low end of each band and then the high end.
We keep both. The true average of what the experts think should lie between them.

**Be careful with the names.** "Optimistic" means optimistic that the computer *gets built*. For
anyone protecting data, that is the worse case.

| Column | Meaning |
|---|---|
| `horizon_years` | Years ahead that experts were asked about |
| `base_year` | The year the counting starts: 2025, when the survey ran |
| `target_year` | `base_year` plus `horizon_years` |
| `interpretation` | `pessimistic` (low end of each band) or `optimistic` (high end) |
| `probability_percent` | Average chance that the computer exists by then, from 0 to 100 |
| `experts` | How many experts answered |
| `event` | Exactly what they were asked about |
| `edition` | Which report this is |

One of the tests rebuilds all ten averages from the raw answers printed in the report's appendix.

## `uk_retention.csv`

| Column | Meaning |
|---|---|
| `category` | Broad group: `business_tax`, `financial`, `pensions`, `employment`, `health`, `legal_property`, or `lifetime` (secret for most or all of a life) |
| `data_type` | The kind of record |
| `measures` | What the period is. See below |
| `minimum_years` | The standard period, in years **after the clock starts**. Blank if the source gives no number |
| `alternative_years_after_death` | A second period that can apply once the person has died, in years after the death. Blank if the source gives none. See below |
| `period_type` | How the period works. See below |
| `open_ended` | `true` if there is no fixed end when the data is created, because it is kept for life or with no limit |
| `clock_starts` | The event the years are counted from |
| `jurisdiction` | Where the rule applies. Rules often differ across the UK's four nations |
| `authority` | `legislation` (the law itself) or `official_guidance` |

`measures` is one of:

- `retention`: records must, or should, be kept this long.
- `confidentiality`: records must stay secret this long.
- `permitted_retention`: the law allows, but does not require, keeping them this long.
- `legal_claim_window`: someone can bring a legal claim for this long. It is **not** a rule to keep
  records, but it is a common reason to.

`period_type` is one of:

- `fixed`: the clock starts at a known point, such as the end of a tax year.
- `after_event`: the clock starts at a later event, such as leaving a job or being discharged. The
  total time is therefore longer than `minimum_years`.
- `to_age`: counted from birth.
- `after_death`: kept for life, then for `minimum_years` more.
- `indefinite`: no end is given.

**`minimum_years` is not always the shortest possible time.** Six rows also have
`alternative_years_after_death`. For example, mental health records are kept for "20 years, or 10
years after death". If the person dies soon after the clock starts, the record could go after about
10 years. The NHS guide does not say which period wins, so treat the end date as uncertain. For
children in care, the law says the second period applies only if the child dies before 18.

**How long data is kept is not the same as how long it must stay secret.** Some kept data is
public, such as the land register. Some data stays sensitive after its minimum period ends. Treat
these numbers as a starting point, not as the answer for your data.

## `uk_milestones.csv`

**Post-quantum cryptography** means encryption designed to resist quantum computers. This table
lists who has said to switch, and by when. The National Cyber Security Centre (NCSC) is the UK
government's cyber security adviser.

| Column | Meaning |
|---|---|
| `issuer` | Who published it |
| `jurisdiction` | Where it applies |
| `instrument` | `guidance`, `government_statement`, `industry_statement` or `executive_order` (an order from the US President to federal agencies) |
| `published` | Publication date |
| `sets_deadline` | `true` if it gives a date to finish something |
| `deadline_year` | The year given. Blank if there is no deadline |
| `deadline_date` | The exact day, only if the source gives one |
| `applies_to` | Who it is aimed at |
| `action` | What they are asked to do |

The NCSC says "by 2028", "by 2031" and "by 2035" without a day. Its December 2026 statement names
1 January 2031 for the middle one. If you need a date for the other two, 1 January is the cautious
choice, but that is our reading and not the NCSC's wording. The NCSC has also
[promised more guidance](https://www.ncsc.gov.uk/blogs/supporting-the-uk-through-the-migration-to-post-quantum-cryptography)
in early 2027, so check for an update. The US rows are there for comparison
and do not bind anyone in the UK.

## What was left out, and why

**Attack costs**

- Papers on the IACR ePrint site, including Chevignard and others (2026/280): the site refused our
  requests, so we could not read them.
- Litinski's 58-second estimate: the paper warns that another limit may apply first.
- The Pinnacle paper's one-week figure: its table says 135,000 qubits and its text says 139,000.
  Its other hardware settings are in the paper but not here.
- Cain and others' smaller parallel RSA design (about 68,000 qubits), to keep one row for each type
  of design.
- Two other neutral-atom estimates (arXiv 2605.03951 and 2612.07454): seen, but not checked closely
  enough to include.
- Error rates for the cat-qubit and Litinski papers, which do not give one that can be compared, and
  for the two fastest Cain designs, which rely on unpublished codes with no stated rate.
- Logical qubit or gate totals for Zhou and Webster (not found in the papers) and gate totals for
  Gouzien (not checked).

**Expert timelines**

- The survey's mid-point figures, because the report says they are not a best estimate.
- A 25-year figure, because the survey did not ask about it.
- Older editions, and forecasts from companies or single experts.

**Retention**

- Banking and investment record rules in the FCA Handbook: the page did not show its text to us.
- National security and other government files: the Public Records Act says when chosen records
  move to an archive, not how long secrets must last.
- NHS records with several possible periods, such as sexual health and fertility treatment, and
  smaller record types.
- Separate rules for Scotland, Wales and Northern Ireland where they differ.
- Trade secrets, legal advice and wills: we did not find one official period to quote.
- When the clock starts for VAT and blood donation records: the sources do not say, and those rows
  state that.

**Milestones**

- The US National Security Agency's December 2026 advisory and the UK Government Security pages:
  both sites refused our requests.
- US budget office memo M-26-15, which carries out the executive order already listed.
