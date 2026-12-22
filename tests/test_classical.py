"""Check the DuckDB benchmark's answers against NumPy, and that its records are well formed.

Times themselves are not tested, because they change with the machine.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np
import pytest

from reality_checks.data_warehouse import classical
from reality_checks.data_warehouse.classical import (
    ABSENT,
    COUNT_ABOVE,
    DISTRIBUTIONS,
    OUTLIER,
    RARE,
    SCANS,
    TOP,
    Distribution,
    Timing,
    fit_speed,
    load,
    make_amounts,
    queries,
    read_timings,
    speeds,
    time_exact,
    time_samples,
)

RESULTS = Path(__file__).resolve().parents[1] / "experiments/data-warehouse/results"


@pytest.mark.parametrize("distribution", DISTRIBUTIONS)
def test_tables_are_reproducible_and_hold_one_of_each_planted_value(
    distribution: Distribution,
) -> None:
    amounts = make_amounts(100_000, distribution)
    assert np.array_equal(amounts, make_amounts(100_000, distribution))
    assert not np.array_equal(amounts, make_amounts(100_000, distribution, seed=1))
    assert [(amounts == value).sum() for value in (RARE, OUTLIER, ABSENT)] == [1, 1, 0]
    assert (amounts > TOP).sum() == 1
    assert amounts.min() >= 0
    assert (amounts > COUNT_ABOVE[distribution]).mean() == pytest.approx(0.1, abs=0.005)


@pytest.mark.parametrize("distribution", DISTRIBUTIONS)
@pytest.mark.parametrize("rows", [10, 1000, 5000])
def test_every_query_agrees_with_numpy(distribution: Distribution, rows: int) -> None:
    amounts = make_amounts(rows, distribution, seed=rows)
    bound = COUNT_ABOVE[distribution]
    with load(amounts) as connection:
        answers = {
            name: connection.execute(sql).fetchall() for name, sql in queries(distribution).items()
        }
    assert answers == {
        "first match": [(RARE,)],
        "no match": [],
        "first match, blocks skipped": [(OUTLIER,)],
        "minimum": [(int(np.min(amounts)),)],
        "count": [(int(np.count_nonzero(amounts > bound)),)],
    }


def test_timing_records_are_well_formed() -> None:
    amounts = make_amounts(200_000, "uniform")
    with load(amounts) as connection:
        exact = time_exact(connection, amounts, "uniform", repeats=3)
        samples = time_samples(connection, amounts, "uniform", repeats=5)
    assert [record.query for record in exact] == list(queries("uniform"))
    assert [record.query for record in samples] == [
        "block sample, 10,000 rows",
        "row sample, 10,000 rows",
    ]
    for record in (*exact, *samples):
        assert (record.rows, record.distribution) == (200_000, "uniform")
        assert 0 < record.fastest_ms <= record.median_ms <= record.slowest_ms
    assert {record.repeats for record in exact} == {3}
    assert {record.repeats for record in samples} == {5}
    for sample in samples:
        assert sample.sample_rows is not None
        assert 0 < sample.sample_rows < 200_000
        assert sample.error_points is not None
        assert 0 < sample.error_points < 10
    # A row sample always has the size asked for.
    assert (samples[1].sample_rows, samples[1].empty_samples) == (10_000, 0)


def test_a_wrong_answer_stops_the_benchmark(monkeypatch: pytest.MonkeyPatch) -> None:
    amounts = make_amounts(1000, "uniform")
    monkeypatch.setattr(classical, "queries", lambda _: {"minimum": "SELECT MAX(amount) FROM t"})
    with load(amounts) as connection, pytest.raises(RuntimeError, match="minimum"):
        time_exact(connection, amounts, "uniform")


def line(rows: int, milliseconds: float, query: str = "count") -> Timing:
    return Timing(rows, "uniform", query, 1, milliseconds, milliseconds, milliseconds)


def test_speed_fit_recovers_a_known_line() -> None:
    speed = fit_speed([line(rows, 2 + rows / 1e6) for rows in (10**5, 10**6, 10**7, 10**8)])
    assert speed.overhead_ms == pytest.approx(2)
    assert speed.rows_per_second == pytest.approx(1e9)
    assert speed.seconds(2**40) == pytest.approx(0.002 + 2**40 / 1e9)


def test_speed_fit_rejects_unusable_timings() -> None:
    with pytest.raises(ValueError, match="two or more"):
        fit_speed([line(10, 1)])
    with pytest.raises(ValueError, match="one query"):
        fit_speed([line(10, 1), line(20, 1, "minimum")])
    with pytest.raises(ValueError, match="do not grow"):
        fit_speed([line(10, 2), line(1000, 1)])


def test_command_line_writes_both_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(classical, "SIZES", (10**5, 10**7))
    classical.main(["--output", str(tmp_path)])
    print(capsys.readouterr().out)
    timings = read_timings(tmp_path / "classical-timings.csv")
    assert {timing.rows for timing in timings} == {10**5, 10**7}
    with (tmp_path / "classical-speeds.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == len(SCANS) * len(DISTRIBUTIONS)
    assert all(row["cpu"] and int(row["logical_cores"]) > 0 for row in rows)
    with pytest.raises(SystemExit):
        classical.main(["--output", str(tmp_path), "--max-rows", "1000"])


def test_committed_results_come_from_one_ci_run_and_are_consistent() -> None:
    timings = read_timings(RESULTS / "classical-timings.csv")
    assert {timing.rows for timing in timings} == {10**5, 10**6, 10**7, 10**8}
    with (RESULTS / "classical-speeds.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len({row["source"] for row in rows}) == 1
    assert rows[0]["source"].startswith("GitHub Actions run ")
    for row, expected in zip(rows, speeds(timings), strict=True):
        assert row["query"] == expected["query"]
        for column in ("rows_per_second", "extrapolated_seconds"):
            assert math.isclose(float(row[column]), expected[column], rel_tol=1e-6)
