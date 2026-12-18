"""Tests for converting dumps to Parquet, using small made-up gzip files."""

import datetime as dt
import gzip
from pathlib import Path

import duckdb
import pytest

from shelf_signal import convert as cv
from shelf_signal.cli import main

# Columns stored in one Parquet file, ignoring the folder name.
FILE_SCHEMA = (
    "select column_name, column_type"
    " from (describe select * from read_parquet($p, hive_partitioning = false))"
)

# Made-up rows in the dump format: work key, edition key or \N, value, date.
RATINGS = [
    "/works/OL1W\t/books/OL1M\t5\t2020-01-02",
    "/works/OL1W\t\\N\t4\t2020-03-04",
    "/works/OL2W\t/books/OL2M\t4\t2021-05-06",
    "/works/OL2W\t/books/OL2M\t4\t2021-05-06",  # identical row: kept (ADR 0013)
    "/works/OL3W\t/books/OL3M\t\\N\t\\N",  # missing values stay NULL, not rejected
    "/works/OL4W\t/books/OL4M\tabc\t2022-01-01",  # rating does not convert
    "/works/OL5W\t/books/OL5M\t4.6\t2022-01-01",  # DuckDB would round this to 5
    "/works/OL6W\t/books/OL6M\t3\t2021-13-40",  # not a real date
    "/works/OL7W\t/books/OL7M\t3\t2021-05-06T10:00",  # DuckDB would drop the time
    "/works/OL8W\t/books/OL8M\tbad\t2021-5-6",  # both bad: one row, counted per column
    "/works/OL10W\t/books/OL10M\t200\t2022-01-01",  # plain digits but does not fit TINYINT
    "/works/OL11W\t/books/OL11M\t4\t0000-01-01",  # year 0 would be read as 1 BC
    "/works/OL9W\t/books/OL9M",  # malformed: two columns missing
]
READING_LOG = [
    "/works/OL1W\t/books/OL1M\tWant to Read\t2019-01-01",
    "/works/OL1W\t\\N\tAlready Read\t2019-02-01",
    "/works/OL2W\t/books/OL2M\tSome New Shelf\t2020-03-01",  # kept: dbt tests check shelves
]


def write_dump(raw_dir: Path, dataset: str, date: str, lines: list[str]) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"ol_dump_{dataset}_{date}.txt.gz"
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))
    return path


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    write_dump(raw, "ratings", "2026-11-30", RATINGS)
    write_dump(raw, "reading-log", "2026-11-30", READING_LOG)
    return raw


def run(raw: Path, out: Path, *datasets: str, **kwargs) -> list[cv.ConvertResult]:
    return cv.convert(
        datasets or cv.DEFAULT_DATASETS, raw, out, temp_dir=out.parent / "tmp", **kwargs
    )


def query(sql: str, params: dict | None = None) -> list[tuple]:
    with duckdb.connect() as con:
        return con.execute(sql, params or {}).fetchall()


def test_writes_typed_partition_per_snapshot(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    ratings, log = run(raw_dir, out)

    assert ratings.path == out / "ratings" / "snapshot_date=2026-11-30" / "data.parquet"
    assert log.path == out / "reading-log" / "snapshot_date=2026-11-30" / "data.parquet"
    schema = query(
        FILE_SCHEMA,
        {"p": str(ratings.path)},
    )
    # Only the four dump columns are stored; snapshot_date comes from the folder name.
    assert schema == [
        ("work_key", "VARCHAR"),
        ("edition_key", "VARCHAR"),
        ("rating", "TINYINT"),
        ("date", "DATE"),
    ]
    rows = query(
        "select * exclude (snapshot_date) from read_parquet($p) order by all",
        {"p": str(ratings.path)},
    )
    assert rows == [
        ("/works/OL1W", "/books/OL1M", 5, dt.date(2020, 1, 2)),
        ("/works/OL1W", None, 4, dt.date(2020, 3, 4)),
        ("/works/OL2W", "/books/OL2M", 4, dt.date(2021, 5, 6)),
        ("/works/OL2W", "/books/OL2M", 4, dt.date(2021, 5, 6)),
        ("/works/OL3W", "/books/OL3M", None, None),
    ]
    log_schema = query(
        FILE_SCHEMA,
        {"p": str(log.path)},
    )
    assert ("shelf", "VARCHAR") in log_schema
    assert log.rows_out == 3


def test_counts_rejected_lines(raw_dir: Path, tmp_path: Path) -> None:
    ratings, log = run(raw_dir, tmp_path / "parquet")
    assert ratings.lines_in == 13
    assert ratings.malformed_lines == 1  # one line, although DuckDB logs two entries
    assert ratings.unconvertible == {"rating": 4, "date": 4}
    assert ratings.rows_out == 5
    assert ratings.rejected == 8
    assert (log.lines_in, log.rejected) == (3, 0)


def test_hive_partitioning_gives_snapshot_date(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    run(raw_dir, out)
    write_dump(raw_dir, "ratings", "2026-10-31", RATINGS[:2])
    run(raw_dir, out, "ratings", snapshot=dt.date(2026, 10, 31))
    counts = query(
        "select snapshot_date, count(*) from read_parquet($g, hive_partitioning = true)"
        " group by 1 order by 1",
        {"g": str(out / "ratings" / "*" / "*.parquet")},
    )
    assert counts == [(dt.date(2026, 10, 31), 2), (dt.date(2026, 11, 30), 5)]


def test_rerun_replaces_and_never_appends(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    first = run(raw_dir, out, "ratings")[0]
    second = run(raw_dir, out, "ratings")[0]
    assert first.rows_out == second.rows_out == 5
    assert query("select count(*) from read_parquet($p)", {"p": str(second.path)}) == [(5,)]
    # A changed dump for the same snapshot replaces the partition completely.
    write_dump(raw_dir, "ratings", "2026-11-30", RATINGS[:1])
    run(raw_dir, out, "ratings")
    assert query("select count(*) from read_parquet($p)", {"p": str(second.path)}) == [(1,)]
    assert list((out / "ratings").iterdir()) == [second.path.parent]
    assert list((out / ".tmp").iterdir()) == []


def test_failed_run_keeps_old_partition(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    good = run(raw_dir, out, "ratings")[0]
    (raw_dir / "ol_dump_ratings_2026-11-30.txt.gz").write_bytes(b"not gzip at all")
    with pytest.raises(cv.ConvertError, match="could not convert") as info:
        run(raw_dir, out, "ratings")
    assert "\n" not in str(info.value)
    assert query("select count(*) from read_parquet($p)", {"p": str(good.path)}) == [(5,)]
    assert list((out / ".tmp").iterdir()) == []


def test_failed_swap_restores_old_partition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "ratings" / "snapshot_date=2026-11-30"
    target.mkdir(parents=True)
    (target / "data.parquet").write_text("old")
    staging = tmp_path / ".tmp" / "job"
    staging.mkdir(parents=True)
    (staging / "data.parquet").write_text("new")

    real_rename = Path.rename

    def rename(self: Path, dest: Path) -> Path:
        if self.name == "new":
            raise OSError("disk full")
        return real_rename(self, dest)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="disk full"):
        cv._swap_in(staging, target)
    assert (target / "data.parquet").read_text() == "old"


def test_no_valid_rows_fails_without_partition(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    write_dump(raw, "ratings", "2026-11-30", ["/works/OL1W\t\\N\tabc\t2020-01-01", "short"])
    out = tmp_path / "parquet"
    with pytest.raises(cv.ConvertError, match=r"no valid rows \(1 malformed lines, 1 rows"):
        run(raw, out, "ratings")
    assert not (out / "ratings").exists()


STAGING = "_2026-11-30_" + "0" * 32  # name pattern of a staging folder, after the dataset


def test_leftover_tmp_folders_are_removed(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    leftover = out / ".tmp" / f"ratings{STAGING}"
    leftover.mkdir(parents=True)
    (leftover / "data.parquet").write_text("partial")
    run(raw_dir, out, "ratings")
    assert list((out / ".tmp").iterdir()) == []


def test_cleanup_leaves_other_datasets_and_unknown_names(raw_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "parquet"
    other_run = out / ".tmp" / f"reading-log{STAGING}"  # a reading-log run still going
    other_run.mkdir(parents=True)
    unknown = out / ".tmp" / "notes.txt"
    unknown.write_text("not ours")
    run(raw_dir, out, "ratings")
    assert other_run.is_dir()
    assert unknown.read_text() == "not ours"


def test_symlinked_tmp_is_refused(raw_dir: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    victim = outside / f"ratings{STAGING}"
    victim.mkdir(parents=True)
    out = tmp_path / "parquet"
    out.mkdir()
    (out / ".tmp").symlink_to(outside, target_is_directory=True)
    with pytest.raises(cv.ConvertError, match="is a symlink"):
        run(raw_dir, out, "ratings")
    assert victim.is_dir()


def test_symlink_inside_tmp_is_unlinked_not_followed(raw_dir: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    out = tmp_path / "parquet"
    (out / ".tmp").mkdir(parents=True)
    link = out / ".tmp" / f"ratings{STAGING}"
    link.symlink_to(outside, target_is_directory=True)
    run(raw_dir, out, "ratings")
    assert not link.exists() and not link.is_symlink()
    assert (outside / "keep.txt").read_text() == "keep"


def test_count_check_catches_dropped_rows(
    raw_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_select = cv._typed_select

    def buggy_select(dataset: str) -> str:  # a filter that wrongly drops one good row
        return real_select(dataset) + " and work_key <> '/works/OL1W' or false"

    monkeypatch.setattr(cv, "_typed_select", buggy_select)
    out = tmp_path / "parquet"
    with pytest.raises(cv.ConvertError, match="wrote 3 rows, expected 5"):
        run(raw_dir, out, "ratings")
    assert not (out / "ratings").exists()


def test_missing_dump_fails(tmp_path: Path) -> None:
    with pytest.raises(cv.ConvertError, match="run `shelf-signal download` first"):
        run(tmp_path / "none", tmp_path / "parquet")


def test_cli_convert(raw_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "parquet"
    assert main(["convert", "--raw-dir", str(raw_dir), "--out-dir", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "ratings: snapshot 2026-11-30, 13 lines in, 5 rows out, 8 rejected" in printed
    assert "reading-log: snapshot 2026-11-30, 3 lines in, 3 rows out, 0 rejected" in printed


def test_cli_convert_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "--raw-dir", str(tmp_path / "none")]) == 1
    assert "convert failed:" in capsys.readouterr().err
