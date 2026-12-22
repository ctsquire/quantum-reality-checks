"""Time the same queries on a real database engine, so quantum has a measured rival.

DuckDB is an analytical database that runs inside a Python process. Run the whole benchmark with
``classical-baseline --output <folder>``. It writes the timings and, from them, the speed of each
query and an extrapolated time for a table of 2^40 (about a trillion) rows.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import platform
import statistics
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np
import numpy.typing as npt

Amounts = npt.NDArray[np.int32]
Distribution = Literal["uniform", "skewed"]

DISTRIBUTIONS: tuple[Distribution, ...] = ("uniform", "skewed")
SIZES = (10**5, 10**6, 10**7, 10**8)
SAMPLE_ROWS = (10**4, 10**5, 10**6)
LARGEST_ROW_SAMPLE = 10**5  # larger row samples take seconds, far longer than an exact count
REPEATS = 9
SAMPLE_REPEATS = 25
SEED = 8
TRILLION = 2**40

TOP = 999_999  # ordinary amounts run from 0 to here
OUTLIER = 1_000_000  # one row holds this, so it is the only row above TOP
RARE = 77_777  # one row holds this, in the thick of both distributions
ABSENT = 77_778  # no row holds this, although nearby amounts are common
#: About one row in ten is above this.
COUNT_ABOVE: dict[Distribution, int] = {"uniform": 899_999, "skewed": 115_129}


def make_amounts(rows: int, distribution: Distribution, seed: int = SEED) -> Amounts:
    """Synthetic whole-number amounts with one rare value halfway and one outlier after it.

    Skewed amounts are mostly small with a long tail, like order values (exponential, mean 50,000).
    """
    if rows < 10:
        raise ValueError("Use at least 10 rows.")
    generator = np.random.default_rng(seed)
    if distribution == "uniform":
        amounts = generator.integers(0, TOP + 1, rows, dtype=np.int32)
    else:
        amounts = np.minimum(generator.exponential(50_000, rows), TOP).astype(np.int32)
    amounts[(amounts == RARE) | (amounts == ABSENT)] = RARE + 2
    amounts[rows // 2] = RARE
    amounts[rows // 2 + 1] = OUTLIER
    return amounts


def load(amounts: Amounts) -> duckdb.DuckDBPyConnection:
    """Copy the amounts into an in-memory DuckDB table called ``t``."""
    connection = duckdb.connect()
    connection.register("source", {"amount": amounts})
    connection.execute("CREATE TABLE t AS SELECT amount FROM source")
    connection.unregister("source")
    return connection


def queries(distribution: Distribution) -> dict[str, str]:
    """The exact queries, by name."""
    return {
        # One match halfway through. DuckDB still scans almost every row when it runs on more than
        # one thread, so treat this as a full scan and not as a measure of stopping early.
        "first match": f"SELECT amount FROM t WHERE amount = {RARE} LIMIT 1",
        # No match, so every row must be checked.
        "no match": f"SELECT amount FROM t WHERE amount = {ABSENT} LIMIT 1",
        # One match, but DuckDB keeps the smallest and largest value of each block of rows and
        # can skip every block except one.
        "first match, blocks skipped": f"SELECT amount FROM t WHERE amount > {TOP} LIMIT 1",
        "minimum": "SELECT MIN(amount) FROM t",
        "count": f"SELECT COUNT(*) FROM t WHERE amount > {COUNT_ABOVE[distribution]}",
    }


def expected_answers(amounts: Amounts, distribution: Distribution) -> dict[str, int | None]:
    """The same answers worked out by NumPy."""
    return {
        "first match": RARE,
        "no match": None,
        "first match, blocks skipped": OUTLIER,
        "minimum": int(amounts.min()),
        "count": int((amounts > COUNT_ABOVE[distribution]).sum()),
    }


@dataclass(frozen=True)
class Timing:
    """Repeated timings of one query on one table."""

    rows: int
    distribution: str
    query: str
    repeats: int
    median_ms: float
    fastest_ms: float
    slowest_ms: float
    #: For sampled counts: average rows in the sample, the typical error in percentage points, and
    #: how many repeats returned no rows at all. The first two leave those empty repeats out.
    sample_rows: int | None = None
    error_points: float | None = None
    empty_samples: int | None = None


def _run(connection: duckdb.DuckDBPyConnection, sql: str) -> tuple[Any, float]:
    start = time.perf_counter()
    row = connection.execute(sql).fetchone()
    return row, 1000 * (time.perf_counter() - start)


def _timing(
    rows: int,
    distribution: str,
    query: str,
    times: Sequence[float],
    sample_rows: int | None = None,
    error_points: float | None = None,
    empty_samples: int | None = None,
) -> Timing:
    return Timing(
        rows=rows,
        distribution=distribution,
        query=query,
        repeats=len(times),
        median_ms=round(statistics.median(times), 4),
        fastest_ms=round(min(times), 4),
        slowest_ms=round(max(times), 4),
        sample_rows=sample_rows,
        error_points=error_points,
        empty_samples=empty_samples,
    )


def time_exact(
    connection: duckdb.DuckDBPyConnection,
    amounts: Amounts,
    distribution: Distribution,
    repeats: int = REPEATS,
) -> list[Timing]:
    """Time each exact query after one untimed warm-up, checking every answer against NumPy."""
    expected = expected_answers(amounts, distribution)
    results = []
    for name, sql in queries(distribution).items():
        times = []
        for attempt in range(repeats + 1):
            row, elapsed = _run(connection, sql)
            answer = None if row is None else row[0]
            if answer != expected[name]:
                raise RuntimeError(f"{name!r} returned {answer}, expected {expected[name]}.")
            if attempt:
                times.append(elapsed)
        results.append(_timing(len(amounts), distribution, name, times))
    return results


def time_samples(
    connection: duckdb.DuckDBPyConnection,
    amounts: Amounts,
    distribution: Distribution,
    repeats: int = SAMPLE_REPEATS,
) -> list[Timing]:
    """Estimate the count's share of rows from random samples, a new sample each time.

    *Block* samples pick whole blocks of rows, so they skip most of the table but their size
    varies. *Row* samples hold exactly the rows asked for, but DuckDB reads the whole table to
    pick them. The error is the root-mean-square gap to the exact share. Rows here are in random
    order. In a sorted table, neighbouring rows are alike and block samples would do worse.
    """
    bound = COUNT_ABOVE[distribution]
    exact = float((amounts > bound).mean())
    results = []
    for wanted in SAMPLE_ROWS:
        if wanted * 10 > len(amounts):
            continue
        percent = 100 * wanted / len(amounts)
        for kind, clause in (
            ("block", f"system({percent} PERCENT)"),
            ("row", f"reservoir({wanted} ROWS)"),
        ):
            if kind == "row" and wanted > LARGEST_ROW_SAMPLE:
                continue
            times, errors, sizes = [], [], []
            for seed in range(repeats + 1):
                row, elapsed = _run(
                    connection,
                    f"SELECT COUNT(*) FILTER (amount > {bound}), COUNT(*) FROM "
                    f"(FROM t TABLESAMPLE {clause} REPEATABLE ({seed}))",
                )
                if not seed:
                    continue  # warm-up
                times.append(elapsed)
                if row[1]:
                    errors.append(100 * (row[0] / row[1] - exact))
                    sizes.append(row[1])
            if not sizes:
                raise RuntimeError(f"Every {kind} sample of {wanted:,} rows was empty.")
            results.append(
                _timing(
                    len(amounts),
                    distribution,
                    f"{kind} sample, {wanted:,} rows",
                    times,
                    sample_rows=round(statistics.mean(sizes)),
                    error_points=round(math.sqrt(statistics.mean(e * e for e in errors)), 4),
                    empty_samples=repeats - len(sizes),
                )
            )
    return results


@dataclass(frozen=True)
class Speed:
    """A query's fixed start-up time and steady speed, from its two largest tables."""

    query: str
    overhead_ms: float
    rows_per_second: float

    def seconds(self, rows: int) -> float:
        """Predicted time at any table size, assuming the speed holds."""
        return self.overhead_ms / 1000 + rows / self.rows_per_second


def fit_speed(timings: Sequence[Timing]) -> Speed:
    """Draw time = overhead + rows ÷ speed through one query's two largest tables.

    Smaller tables are left out because they ran quicker per row in these tests, which would flatter
    an extrapolation to bigger ones.
    """
    if len({t.query for t in timings}) != 1 or len({t.rows for t in timings}) < 2:
        raise ValueError("Fit one query measured at two or more table sizes.")
    smaller, larger = sorted(timings, key=lambda timing: timing.rows)[-2:]
    per_row = (larger.median_ms - smaller.median_ms) / (larger.rows - smaller.rows)
    if per_row <= 0:
        raise ValueError("The timings do not grow with the table.")
    overhead = max(0.0, larger.median_ms - per_row * larger.rows)
    return Speed(larger.query, overhead, 1000 / per_row)


def hardware() -> dict[str, str | int]:
    """Describe the machine, as far as the operating system says."""
    cpu = platform.processor() or platform.machine()
    memory: str | int = "unknown"
    cpu_info = Path("/proc/cpuinfo")
    if cpu_info.exists():
        names = [line for line in cpu_info.read_text().splitlines() if "model name" in line]
        cpu = names[0].split(":", 1)[1].strip() if names else cpu
        memory_info = Path("/proc/meminfo").read_text().splitlines()[0]
        memory = round(int(memory_info.split()[1]) / 1024**2)
    run = os.environ.get("GITHUB_RUN_ID")
    return {
        "cpu": cpu,
        "logical_cores": os.cpu_count() or 0,
        "memory_gib": memory,
        "duckdb_version": duckdb.__version__,
        "source": f"GitHub Actions run {run}" if run else "local run",
    }


def benchmark(sizes: Sequence[int] = SIZES) -> list[Timing]:
    """Time every query on every table."""
    results = []
    for rows in sizes:
        for distribution in DISTRIBUTIONS:
            amounts = make_amounts(rows, distribution)
            with load(amounts) as connection:
                results += time_exact(connection, amounts, distribution)
                results += time_samples(connection, amounts, distribution)
    return results


#: Queries whose work grows with the table, so a speed in rows per second makes sense.
SCANS = ("first match", "no match", "minimum", "count")


def speeds(timings: Sequence[Timing]) -> list[dict[str, Any]]:
    """Fit each scan's speed on each kind of table and extrapolate it to 2^40 rows."""
    results = []
    for distribution in DISTRIBUTIONS:
        for query in SCANS:
            speed = fit_speed(
                [t for t in timings if t.query == query and t.distribution == distribution]
            )
            results.append(
                {
                    "distribution": distribution,
                    "query": query,
                    "overhead_ms": round(speed.overhead_ms, 4),
                    "rows_per_second": round(speed.rows_per_second),
                    "extrapolated_rows": TRILLION,
                    "extrapolated_seconds": round(speed.seconds(TRILLION), 1),
                }
            )
    return results


def _write(path: Path, records: Sequence[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def read_timings(path: Path) -> list[Timing]:
    """Read timings back from the CSV this module writes."""
    with path.open(encoding="utf-8", newline="") as source:
        return [
            Timing(
                rows=int(row["rows"]),
                distribution=row["distribution"],
                query=row["query"],
                repeats=int(row["repeats"]),
                median_ms=float(row["median_ms"]),
                fastest_ms=float(row["fastest_ms"]),
                slowest_ms=float(row["slowest_ms"]),
                sample_rows=int(row["sample_rows"]) if row["sample_rows"] else None,
                error_points=float(row["error_points"]) if row["error_points"] else None,
                empty_samples=int(row["empty_samples"]) if row["empty_samples"] else None,
            )
            for row in csv.DictReader(source)
        ]


def main(arguments: Sequence[str] | None = None) -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Time warehouse queries on DuckDB.")
    parser.add_argument("--output", type=Path, required=True, help="folder for the two CSV files")
    parser.add_argument(
        "--max-rows", type=int, default=max(SIZES), help="skip larger tables (default: 10^8)"
    )
    options = parser.parse_args(arguments)
    sizes = [size for size in SIZES if size <= options.max_rows]
    if len(sizes) < 2:
        parser.error("--max-rows must allow at least two table sizes (1,000,000 or more)")
    timings, machine = benchmark(sizes), hardware()
    options.output.mkdir(parents=True, exist_ok=True)
    _write(options.output / "classical-timings.csv", [asdict(t) | machine for t in timings])
    _write(options.output / "classical-speeds.csv", [s | machine for s in speeds(timings)])
    width = max(len(timing.query) for timing in timings)
    print(machine)
    for timing in timings:
        error = "" if timing.error_points is None else f"  ±{timing.error_points} points"
        print(
            f"{timing.rows:>11,} {timing.distribution:<8} {timing.query:<{width}} "
            f"{timing.median_ms:>10.3f} ms  ({timing.fastest_ms:.3f} to "
            f"{timing.slowest_ms:.3f}){error}"
        )


if __name__ == "__main__":
    main()
