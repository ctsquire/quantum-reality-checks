# When does UK data need protecting against future quantum computers?

**For records that must stay secret for decades, probably already. For records that matter for only a
few years, there is still time, but not much slack.**

A future quantum computer could break the encryption that protects most data sent today. Nobody
knows when, and experts disagree widely. Take data sent at the start of 2027. Going by the average
answers in a 2025 survey of 26 experts, the chance that such a computer arrives while the data still
needs to be secret is:

- **at least 81%** if it must stay secret for **30 years**;
- **between 5% and 49%** for **6 years**, a common period for tax records;
- **at most 15%** for **3 years**.

Count the years from when the data is sent. Many official periods start later, such as when a job or
a treatment ends, so the real time is longer and the chance is higher.

The ranges are wide mainly because the survey skipped years and took its answers in bands. They do
not show how far apart the experts were: single answers differed much more than this.

![Bar chart of 31 kinds of UK data, showing how long each would need to stay secret from the start of 2027, against the official target dates of 2028, 2031 and 2035 and the experts' chances for 2030 to 2055](results/uk-data-exposure.png)

*Dashed lines are the target dates set by the National Cyber Security Centre (NCSC), the UK
government's cyber security adviser. Dotted lines are the years the survey asked about.*

> **This is an illustration built from public estimates. It is not security or legal advice.** It
> also treats how long a record is *kept* as a stand-in for how long it must stay *secret*. Those
> are different things: see [the main limit](#the-main-limit-keeping-is-not-the-same-as-secrecy).

## Why it matters

**Encryption** scrambles data so that only someone with the right key can read it. Most data sent
over the internet relies on **public-key cryptography**, where one key is shared openly and a
matching one stays private. It works because getting from the open key to the private one would take
an ordinary computer far too long. The two common kinds are **RSA**, which rests on very large
numbers being hard to split into their factors, and **elliptic curve** cryptography, which rests on
a different hard problem and uses shorter keys.

A quantum computer that was big and reliable enough could solve both problems. That machine is
called a **cryptographically relevant quantum computer**. None is known to exist today.

So why act now? Because of **harvest now, decrypt later**: someone can copy scrambled data today,
store it, and read it once the machine exists. Changing the encryption later cannot protect a copy
that has already been taken.

The fix is **post-quantum cryptography**: encryption that runs on ordinary computers and is designed
to resist quantum ones. Moving to it is called **migration**. It can take a large organisation
years, because encryption is buried in so many systems.

New to the words? The [glossary](../../GLOSSARY.md) explains each one.

## How we worked it out

**Mosca's inequality**, named after the researcher
[Michele Mosca](https://doi.org/10.1109/MSP.2018.3761723), is a simple test. Data is exposed if:

> years it must stay secret + years until migration finishes > years until the machine exists

For example, take data that must stay secret for 6 years, at an organisation that finishes migrating
in 8. The last data sent the old way stays sensitive until 14 years from now. If the machine arrives
sooner than that, the data is exposed.

1. **How long data must stay secret** comes from [36 published UK
   periods](data/README.md#uk_retentioncsv), mostly laws and official guidance. We could use 31.
2. **When the machine might exist** comes from [the expert survey](data/README.md#expert_timelinescsv).
   Experts chose bands, such as "about 50%". The survey averages them twice, using the low and then
   the high end of each band. We use both, so every result is a range.
3. **How long migration takes is our assumption.** It differs for every organisation, so we show
   four cases: data sent on the first day, before any migration, and migrations that finish in 4, 8
   or 12 years. Finishing in 4 or 8 years would meet the 2031 and 2035 milestones below.

Every sum counts from 1 January 2027, not from today's date, so the results do not change each time
the code runs.

**We do not guess between survey years.** The survey asked about 2030, 2035, 2040, 2045 and 2055. For
2033, we take the low figure for 2030 and the high figure for 2035. After 2055 we only say "at
least". This makes some ranges wide, and makes them jump from one year to the next.

## Results

### Look up your own data

Find how long your data must stay secret. The figure is the chance that a code-breaking machine
exists before that time is up. The last three columns are for data sent just before migration
finishes, which is the worst case.

| Must stay secret for | Sent at the start of 2027 | Migration finishes 2031 | Migration finishes 2035 | Migration finishes 2039 |
|---|---|---|---|---|
| 0 years | 0% to 15% | 5% to 49% | 5% to 49% | 28% to 70% |
| 3 years | 0% to 15% | 5% to 49% | 28% to 70% | 51% to 86% |
| 6 years | 5% to 49% | 28% to 70% | 51% to 86% | 51% to 86% |
| 10 years | 28% to 70% | 51% to 86% | 51% to 86% | 69% to 93% |
| 20 years | 69% to 93% | 69% to 93% | 69% to 93% | at least 81% |
| 30 years | at least 81% | at least 81% | at least 81% | at least 81% |
| 100 years | at least 81% | at least 81% | at least 81% | at least 81% |

Even data that is worthless a moment later carries some risk if migration is slow, because the
machine could arrive while the old encryption is still in use.

This is the chance that the data *could* be read, not that it *will* be. Someone would also have to
copy it, and have use of the machine.

### Examples of UK data

"Finish by" is the same test turned round: when would migration have to finish?

- The **earlier** year is the cautious one. It protects the data unless the machine arrives before
  2030, which the experts put at no more than 15%.
- The **later** year is the last one before exposure is more likely than not even on the low reading,
  which gives a 51% chance by 2040. Finishing then is not safe: the chance is still 28% to 70%.

| Kind of data | Secret for (years) | Sent at the start of 2027 | Migration finishes 2031 | Migration finishes 2035 | Finish by |
|---|---|---|---|---|---|
| Employer payroll (PAYE) records | 3 | 0% to 15% | 5% to 49% | 28% to 70% | 2027 to 2037 |
| Limited company accounting and tax records | 6 | 5% to 49% | 28% to 70% | 51% to 86% | 2024 to 2034 |
| Adult health records | 8 or more | 5% to 49% | 28% to 70% | 51% to 86% | 2022 to 2032 |
| Children's health records | 8 to 25 | 5% to 93% | 28% or more | 51% or more | 2005 to 2032 |
| Mental health records | 10 to 20 or more | 28% to 93% | 51% to 93% | 51% to 93% | 2010 to 2030 |
| Maternity records | 25 or more | 69% to 93% | at least 81% | at least 81% | 2005 to 2015 |
| Personal answers to the census | 100 | at least 81% | at least 81% | at least 81% | 1930 to 1940 |

In the second column, "or more" means the clock starts at a future event, such as leaving hospital.
We count as if it happened at the start of 2027. If it happens later, the chance is higher and the
finish date earlier.

Of the 31 kinds of data, **at least 10 have already passed both years**. On our assumptions, 18 more
have passed only the cautious one and 3 have passed neither. **Those last two counts may be too
hopeful.** Of these 21 kinds, 11 could need keeping for longer than we count. Most of them start
their clock at a future event, and we assume it happens at the start of 2027. GP records, for example,
are kept for the patient's whole life plus 10 years. The full lists are in
[chances](results/chance-by-data-type.csv) and [finish dates](results/finish-by.csv).

**A date in the past does not mean it is too late to bother.** It means data sent the old way is
already at risk, and each further year adds more. Migrating stops the pile growing.

### Next to the official milestones

The NCSC has set [three milestones](https://www.ncsc.gov.uk/guidance/pqc-migration-timelines). They
are guidance, not law. They are aimed mainly at large organisations and critical services, but the
NCSC says the core timelines are relevant to all organisations. The last column shows which data
would meet its *later* "finish by" year.

| By | What the NCSC asks for | Early enough for the later year if data must stay secret for |
|---|---|---|
| 2028 | Goals set, systems checked and a first plan made | Not applicable: this is a planning date |
| 2031 | The earliest, highest-priority migration finished | 9 years or less |
| 2035 | All systems migrated | 5 years or less |

Neither date meets the cautious year for any data, because both fall after 2030. So the order of work
matters as much as the final date: move the systems that carry long-lived secrets first. To find
your start date, take the finish year and subtract how long migration will take you.

A sister project, the [UK Post-Quantum Readiness Tracker](https://ctsquire.github.io/uk-post-quantum-readiness-tracker/),
checks which UK banks, NHS trusts and central government bodies already accept quantum-safe
connections to their public websites and email. That can be the work of a hosting company, and it
does not show how data is protected inside an organisation's own systems.

## What this does and doesn't show

### The main limit: keeping is not the same as secrecy

Almost all the periods here say how long a record must be **kept**. Of the 31, only the census rule
says how long something must stay **secret**. The rule for [children in
care](https://www.legislation.gov.uk/uksi/2010/959/regulation/50) also says their records must be
treated as confidential, but gives no end date for that. Some data stops being sensitive long before it can be
deleted. Some, such as a medical diagnosis, can stay sensitive long after. Use the look-up table with
your own judgement of how long your data matters.

### Other limits

- **Nobody knows the date.** The ranges cover two ways of reading the experts' *average*. Single
  experts were much further apart: for 2040, three of the 26 said 5% or less and two said 99% or
  more. The machine could also come sooner than any of them expect, or never.
- **It is one survey, from 2025.** We have not adjusted it for anything that has happened since.
- **It assumes the data is protected by RSA or elliptic curves alone.** The survey asked only about
  RSA. We assume elliptic curves would fall at the same time.
- **Dates are only good to within a year or two.** The survey gives no exact day. Several tax clocks
  start after the end of a tax or company year, so real periods can run longer than shown.
- **For children's records**, the period depends on the child's age. NHS records are
  [kept until the 25th birthday, or the 26th if the patient was 17 when treatment
  ended](https://digital.nhs.uk/data-and-information/information-governance/guidance/records-management-code-of-practice/appendix-ii/retention-schedule-care-records).
  So we show 25 years for a newborn and 8 for someone about to turn 18.
- **Where a source gives two periods**, such as "20 years, or 10 years after death", we show both
  ends. The source does not say which one wins.
- **Five of the 36 rows are left out** ([list](results/left-out.csv)). Pension member records, police
  DNA records and the land register have no number of years, and the land register is public anyway. If
  something truly must stay secret for ever, the 100-year line is the one to read. The other two
  say how long someone can bring a legal claim, which is not a rule about keeping data at all.

### What is missing

The dataset also lists [published estimates](data/README.md#attack_costscsv) of how large the machine
would have to be. **They are not used in these sums, and they cannot be compared like for like,**
because each paper assumes different hardware. One RSA design needs 20 million quantum bits
(qubits) and about 7 hours. Another needs about 11,000 and more than 100 years. The smaller number is
not simply "better".

[A separate note](notes/common-hardware.md) now puts those estimates on the same footing. These sums
do not use it. They still rest on expert opinion about dates, and do not test whether the engineering
supports that opinion.

## What others found

- [Mosca (2018)](https://doi.org/10.1109/MSP.2018.3761723) set out the inequality used here. The idea
  is his. This experiment only applies it to UK records.
- The [Global Risk Institute survey](data/README.md#expert_timelinescsv) supplies every chance here.
- The NCSC [said in December 2026](https://www.ncsc.gov.uk/news/ncsc-advises-urgent-action-on-migration-to-post-quantum-cryptography)
  that the highest-priority work should be complete by 1 January 2031. These results also suggest
  doing the most important data first.

## For those who want the maths

Write *X* for years of secrecy, *Y* for years until migration finishes, and *Z* for years until the
machine exists. Data is exposed when *X* + *Y* > *Z*. *Z* is unknown, so we want the chance that
*Z* < *X* + *Y*.

That chance can only rise with time. Let *a* be the last survey year before 2027 + *X* + *Y*, and
*b* the next survey year. The chance is then at least the low reading for *a* and at most the high
reading for *b*. Before the first survey year, the lower end is 0%. After the last, there is no
upper end.

Solving for the finish year gives (survey year − *X*). The cautious year uses 2030, the survey's
first year. The later year uses 2040, the first year whose low reading is at least 50%. When *X* is
a range, the cautious year uses the longest stated period and the later year uses the shortest.

The code is in [`exposure.py`](../../src/reality_checks/uk_quantum_safe/exposure.py).

## Reproduce it

From the top folder of the repository:

```bash
pip install -e ".[dev]"
python scripts/uk_data_exposure.py
pytest tests/test_uk_exposure.py
```

The script reads only the committed [evidence tables](data/README.md). The tests rebuild every results
table and check every number on this page against them.
[This GitHub Actions run](https://github.com/ctsquire/quantum-reality-checks/actions/runs/51164021240)
rebuilt them on four versions of Python. No quantum code is involved, so no simulator or QDK version
affects the results.
