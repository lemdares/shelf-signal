"""Tests for dump profiling, using small made-up gzip files written by the tests."""

import datetime as dt
import gzip
from pathlib import Path

import duckdb
import pytest

from shelf_signal import profile as pf
from shelf_signal.cli import main

# Made-up rows in the dump format: work key, edition key or \N, value, date.
RATINGS = [
    "/works/OL1W\t/books/OL1M\t5\t2020-01-02",
    "/works/OL1W\t\\N\t4\t2020-03-04",
    "/works/OL2W\t/books/OL2M\t4\t2021-05-06",
    "/works/OL2W\t/books/OL2M\t4\t2021-05-06",  # exact duplicate of the row above
    "/works/OL2W\t/books/OL2M\t4\t2021-05-06",  # and a second copy
    "/works/OL3W\t/books/OL3M\t1\t2021-13-40",  # invalid date
    "works/OL4W\t/books/OL4M\t3\t2022-07-08",  # malformed work key
    "/works/OL5W\tOL5M\t2\t2022-07-08",  # malformed edition key
    "/works/OL6W\t/books/OL6M",  # two columns missing: still one rejected line
    "/works/OL7W\t/books/OL7M\t5\t2022-01-01\textra",  # too many columns: rejected
]
READING_LOG = [
    "/works/OL1W\t/books/OL1M\tWant to Read\t2019-01-01",
    "/works/OL1W\t\\N\tAlready Read\t2019-02-01",
    "/works/OL2W\t/books/OL2M\tWant to Read\t2020-03-01",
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


def test_ratings_profile_counts_every_problem(raw_dir: Path, tmp_path: Path) -> None:
    _, [ratings, _] = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")

    assert ratings.rows == 8  # 10 lines minus 2 rejected
    assert ratings.rejected_rows == 2
    assert ratings.nulls == {"work_key": 0, "edition_key": 1, "rating": 0, "date": 0}
    assert ratings.bad_work_keys == 1
    assert ratings.bad_edition_keys == 1  # \N is missing, not malformed
    assert ratings.duplicate_rows == 2
    assert ratings.invalid_dates == 1
    assert (ratings.min_date, ratings.max_date) == ("2020-01-02", "2022-07-08")
    assert ratings.rows_per_year == {
        "2020": 2,
        "2021": 3,
        "2022": 2,
        "invalid or missing": 1,
    }
    assert ratings.value_counts == {"1": 1, "2": 1, "3": 1, "4": 4, "5": 1}
    assert ratings.distinct_works == 5  # the two rejected lines do not count
    assert ratings.distinct_editions == 5


def test_reading_log_uses_shelf_column(raw_dir: Path, tmp_path: Path) -> None:
    _, [_, log] = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    assert log.value_column == "shelf"
    assert log.value_counts == {
        "Already Read": 1,
        "Currently Reading": 0,
        "Stopped Reading": 0,
        "Want to Read": 2,
    }
    assert (log.other_values, log.other_rows) == (0, 0)
    assert log.rejected_rows == 0
    assert log.rejected_by_type == {}
    assert log.duplicate_rows == 0
    assert log.nulls == {"work_key": 0, "edition_key": 1, "shelf": 0, "date": 0}
    assert log.rows_per_year == {"2019": 2, "2020": 1}
    assert (log.invalid_dates, log.non_iso_dates) == (0, 0)


def test_rejects_are_grouped_by_duckdb_error_type(raw_dir: Path, tmp_path: Path) -> None:
    _, [ratings, _] = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    assert ratings.rejected_by_type == {"MISSING COLUMNS": 1, "TOO MANY COLUMNS": 1}


def test_unexpected_values_are_counted_but_never_printed(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    secret = "Shelf from a vandalised row"
    lines = [
        "/works/OL1W\t\\N\tWant to Read\t2020-01-01",
        f"/works/OL2W\t\\N\t{secret}\t2020-01-01",
        f"/works/OL3W\t\\N\t{secret}\t2020-01-01",
        "/works/OL4W\t\\N\twant to read\t2020-01-01",  # wrong case is not a known value
    ]
    write_dump(raw, "reading-log", "2026-11-30", lines)
    report, [log] = pf.profile(("reading-log",), raw_dir=raw, out_dir=tmp_path / "out")
    assert log.value_counts["Want to Read"] == 1
    assert (log.other_values, log.other_rows) == (2, 3)
    text = report.read_text()
    assert secret not in text
    assert "want to read" not in text
    assert "Other (2 distinct, not listed) | 3 |" in text


def test_dates_not_in_iso_format_are_counted(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    lines = [
        "/works/OL1W\t\\N\t5\t2020-01-01",
        "/works/OL2W\t\\N\t5\t2020-1-1",  # real date, not YYYY-MM-DD
        "/works/OL3W\t\\N\t5\t2020-01-01T10:00",  # has a time part
    ]
    write_dump(raw, "ratings", "2026-11-30", lines)
    _, [ratings] = pf.profile(("ratings",), raw_dir=raw, out_dir=tmp_path / "out")
    assert ratings.non_iso_dates == 2


def test_report_has_aggregates_but_no_rows(raw_dir: Path, tmp_path: Path) -> None:
    report, _ = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    text = report.read_text()

    assert report.name == "2026-11-30.md"
    assert "| Rows | 8 |" in text
    assert "| Rejected rows (malformed lines) | 2 |" in text
    assert "| Want to Read | 2 | 66.67% |" in text
    # No keys from the dumps appear in the report, so no row can be reconstructed.
    assert "/works/" not in text
    assert "/books/" not in text


def test_picks_latest_snapshot_and_honours_explicit_one(raw_dir: Path, tmp_path: Path) -> None:
    write_dump(raw_dir, "ratings", "2026-10-31", RATINGS[:2])
    write_dump(raw_dir, "reading-log", "2026-10-31", READING_LOG[:1])

    latest, _ = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    assert latest.name == "2026-11-30.md"

    older, [ratings, _] = pf.profile(
        raw_dir=raw_dir, out_dir=tmp_path / "out", snapshot=dt.date(2026, 10, 31)
    )
    assert older.name == "2026-10-31.md"
    assert ratings.rows == 2


def test_ignores_temp_and_unrelated_files(raw_dir: Path, tmp_path: Path) -> None:
    (raw_dir / ".ol_dump_ratings_2026-12-31.txt.gz.abc.part").write_bytes(b"partial")
    (raw_dir / "ol_dump_ratings_2026-02-30.txt.gz").write_bytes(b"impossible date")
    report, _ = pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    assert report.name == "2026-11-30.md"


def test_mismatched_snapshots_fail(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    write_dump(raw, "ratings", "2026-11-30", RATINGS)
    write_dump(raw, "reading-log", "2026-10-31", READING_LOG)
    with pytest.raises(pf.ProfileError, match="different snapshots"):
        pf.profile(raw_dir=raw, out_dir=tmp_path / "out")


def test_missing_dump_fails(tmp_path: Path) -> None:
    with pytest.raises(pf.ProfileError, match="run `shelf-signal download` first"):
        pf.profile(raw_dir=tmp_path / "empty", out_dir=tmp_path / "out")


def test_empty_dump_fails(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    write_dump(raw, "ratings", "2026-11-30", [])
    with pytest.raises(pf.ProfileError, match=r"no valid rows \(0 rejected\)"):
        pf.profile(("ratings",), raw_dir=raw, out_dir=tmp_path / "out")


def test_all_rows_rejected_says_how_many(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    write_dump(raw, "ratings", "2026-11-30", ["only\tthree\tcolumns", "one column"])
    with pytest.raises(pf.ProfileError, match=r"no valid rows \(2 rejected\)"):
        pf.profile(("ratings",), raw_dir=raw, out_dir=tmp_path / "out")


def test_corrupt_gzip_fails_cleanly(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "ol_dump_ratings_2026-11-30.txt.gz").write_bytes(b"not gzip at all")
    with pytest.raises(pf.ProfileError, match="could not read") as info:
        pf.profile(("ratings",), raw_dir=raw, out_dir=tmp_path / "out")
    assert "\n" not in str(info.value)  # first line of the DuckDB error only


def test_cli_profile(raw_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert main(["profile", "--raw-dir", str(raw_dir), "--out-dir", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "ratings: 8 rows, 2 rejected" in printed
    assert (out / "2026-11-30.md").exists()


def test_cli_profile_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["profile", "--raw-dir", str(tmp_path / "none")]) == 1
    assert "profile failed:" in capsys.readouterr().err


def test_duckdb_error_keeps_first_line_only(
    raw_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # DuckDB CSV errors can quote the offending dump line after the first line.
    def fail(*_args: object) -> None:
        raise duckdb.InvalidInputException("CSV Error on Line: 5\nOriginal Line: made-up-text")

    monkeypatch.setattr(pf, "profile_dataset", fail)
    with pytest.raises(pf.ProfileError) as info:
        pf.profile(raw_dir=raw_dir, out_dir=tmp_path / "out")
    message = str(info.value)
    assert message == "DuckDB could not read a dump: InvalidInputException: CSV Error on Line: 5"
