"""Tests for the DuckDB views and the one-command ingest, on small made-up dumps."""

import datetime as dt
import gzip
from pathlib import Path

import duckdb
import pytest

from shelf_signal import convert as cv
from shelf_signal import download as dl
from shelf_signal import ingest as ig
from shelf_signal import load as ld
from shelf_signal.cli import main

OCT, NOV = dt.date(2026, 10, 31), dt.date(2026, 11, 30)
RATINGS = ["/works/OL1W\t/books/OL1M\t5\t2020-01-02", "/works/OL2W\t\\N\t4\t2020-03-04"]
READING_LOG = ["/works/OL1W\t\\N\tWant to Read\t2019-01-01"]


def write_dump(raw_dir: Path, dataset: str, snapshot: dt.date, lines: list[str]) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"ol_dump_{dataset}_{snapshot}.txt.gz"
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))
    return path


def add_snapshot(data: Path, snapshot: dt.date, ratings: list[str] = RATINGS) -> None:
    write_dump(data / "raw", "ratings", snapshot, ratings)
    write_dump(data / "raw", "reading-log", snapshot, READING_LOG)
    cv.convert(
        raw_dir=data / "raw", out_dir=data / "parquet", snapshot=snapshot, temp_dir=data / "tmp"
    )


def run_load(data: Path, **kwargs) -> list[ld.LoadResult]:
    return ld.load(
        parquet_dir=data / "parquet", database=data / "db.duckdb", temp_dir=data / "tmp", **kwargs
    )


def query(database: Path, sql: str) -> list[tuple]:
    with duckdb.connect(str(database), read_only=True) as con:
        return con.execute(sql).fetchall()


def replace_parquet(data: Path, select: str, snapshot: dt.date = NOV) -> None:
    """Overwrite one ratings file with the result of a query."""
    file = data / "parquet" / "ratings" / f"snapshot_date={snapshot}" / "data.parquet"
    with duckdb.connect() as con:
        con.execute(f"copy ({select}) to $p (format parquet)", {"p": str(file)})


@pytest.fixture
def data(tmp_path: Path) -> Path:
    add_snapshot(tmp_path / "data", NOV)
    return tmp_path / "data"


def test_views_have_typed_columns_and_snapshot_date(data: Path) -> None:
    results = run_load(data)
    assert [(r.view, r.rows) for r in results] == [
        ("raw.ratings", {NOV: 2}),
        ("raw.reading_log", {NOV: 1}),
    ]
    db = data / "db.duckdb"
    columns = "select column_name, column_type from (describe raw.{})"
    common = [("work_key", "VARCHAR"), ("edition_key", "VARCHAR")]
    dates = [("date", "DATE"), ("snapshot_date", "DATE")]
    assert query(db, columns.format("ratings")) == [*common, ("rating", "TINYINT"), *dates]
    assert query(db, columns.format("reading_log")) == [*common, ("shelf", "VARCHAR"), *dates]
    # Only views: the rows stay in the Parquet files.
    assert query(db, "select distinct table_type from information_schema.tables") == [("VIEW",)]


def test_rerun_gives_the_same_counts(data: Path) -> None:
    assert run_load(data) == run_load(data)


def test_snapshots_stay_separate(data: Path) -> None:
    add_snapshot(data, OCT, RATINGS[:1])
    assert run_load(data)[0].rows == {OCT: 1, NOV: 2}


def test_views_work_from_another_directory(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(data.parent)
    ld.load(parquet_dir=Path("data/parquet"), database=Path("data/db.duckdb"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert query(data / "db.duckdb", "select count(*) from raw.ratings") == [(2,)]


def test_path_with_quote_is_escaped(tmp_path: Path) -> None:
    data = tmp_path / "reader's data"
    add_snapshot(data, NOV)
    assert run_load(data)[0].rows == {NOV: 2}


@pytest.mark.parametrize("name", ["data[1]", "data*", "data?", "da\\ta"])
def test_path_with_pattern_character_fails(tmp_path: Path, name: str) -> None:
    with pytest.raises(ld.LoadError, match="reads as a pattern"):
        run_load(tmp_path / name)


def test_view_that_reads_other_files_fails(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other = data.parent / "other"
    add_snapshot(other, NOV, RATINGS[:1])
    real_view_sql = ld._view_sql
    monkeypatch.setattr(ld, "_view_sql", lambda _dir, ds: real_view_sql(other / "parquet", ds))
    with pytest.raises(ld.LoadError, match="returns 2026-11-30: 1 rows, but the files hold"):
        run_load(data)


@pytest.mark.parametrize("bad_snapshot", [OCT, NOV], ids=["first file", "last file"])
@pytest.mark.parametrize(
    "select",
    [
        "select 'w' as work_key, 'e' as edition_key, 5::tinyint as rating",  # no date
        "select 'w' as work_key, 'e' as edition_key, '5' as rating, date '2020-01-01' as date",
    ],
    ids=["missing column", "wrong type"],
)
def test_unexpected_columns_fail(data: Path, select: str, bad_snapshot: dt.date) -> None:
    add_snapshot(data, OCT)
    replace_parquet(data, select, bad_snapshot)
    with pytest.raises(ld.LoadError, match="expected"):
        run_load(data)


def test_empty_file_fails(data: Path) -> None:
    replace_parquet(
        data,
        "select 'w' as work_key, 'e' as edition_key, 5::tinyint as rating,"
        " date '2020-01-01' as date where false",
    )
    with pytest.raises(ld.LoadError, match="has no rows"):
        run_load(data)


def test_failed_load_keeps_all_old_views(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_load(data)
    before = query(
        data / "db.duckdb", "select view_name, sql from duckdb_views() where not internal"
    )
    # The first view is already replaced when creating the second one fails.
    real_load_dataset = ld._load_dataset

    def fail_on_second(con, parquet_dir: Path, dataset: str, expected) -> ld.LoadResult:
        if dataset == "reading-log":
            raise ld.LoadError("second view failed")
        return real_load_dataset(con, parquet_dir, dataset, expected)

    monkeypatch.setattr(ld, "_load_dataset", fail_on_second)
    other = data.parent / "other"
    add_snapshot(other, NOV)
    with pytest.raises(ld.LoadError, match="second view failed"):
        ld.load(parquet_dir=other / "parquet", database=data / "db.duckdb", temp_dir=data / "tmp")
    after = query(
        data / "db.duckdb", "select view_name, sql from duckdb_views() where not internal"
    )
    assert after == before


@pytest.mark.parametrize("name", ["snapshot_date=latest", "snapshot_date=20261031"])
def test_unexpected_folder_fails(data: Path, name: str) -> None:
    (data / "parquet" / "ratings" / name).mkdir()
    with pytest.raises(ld.LoadError, match="unexpected folder name"):
        run_load(data)


def test_folder_without_parquet_fails(data: Path) -> None:
    (data / "parquet" / "ratings" / f"snapshot_date={OCT}").mkdir()
    with pytest.raises(ld.LoadError, match=r"has no data\.parquet"):
        run_load(data)


def test_damaged_parquet_fails_cleanly(data: Path) -> None:
    (data / "parquet" / "ratings" / f"snapshot_date={NOV}" / "data.parquet").write_text("broken")
    with pytest.raises(ld.LoadError, match="could not create the views in"):
        run_load(data)


def test_file_error_fails_cleanly(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(self: Path) -> bool:
        raise PermissionError("permission denied")

    monkeypatch.setattr(Path, "is_file", denied)
    with pytest.raises(ld.LoadError, match="file error: permission denied"):
        run_load(data)


def test_cli_load(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--parquet-dir", str(data / "parquet"), "--database", str(data / "db.duckdb")]
    assert main(["load", *args]) == 0
    assert "raw.ratings: snapshot 2026-11-30, 2 rows" in capsys.readouterr().out


def test_cli_load_without_parquet_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "db.duckdb"
    assert main(["load", "--parquet-dir", str(tmp_path), "--database", str(db)]) == 1
    assert "load failed: no ratings Parquet" in capsys.readouterr().err
    assert not db.exists()


def fake_download(snapshots: dict[str, dt.date]):
    """Stand-in for dl.download: the dumps are already in raw_dir, no network."""

    def download(raw_dir: Path) -> list[dl.DownloadResult]:
        return [
            dl.DownloadResult(ds, snap, raw_dir / f"ol_dump_{ds}_{snap}.txt.gz", 1, True)
            for ds, snap in snapshots.items()
        ]

    return download


def test_cli_ingest_twice_gives_the_same_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    write_dump(data / "raw", "ratings", NOV, RATINGS)
    write_dump(data / "raw", "reading-log", NOV, READING_LOG)
    monkeypatch.setattr(dl, "download", fake_download({"ratings": NOV, "reading-log": NOV}))
    outputs = []
    for _ in range(2):
        assert main(["ingest", "--data-dir", str(data)]) == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]
    assert "raw.ratings: snapshot 2026-11-30, 2 rows" in outputs[0]
    assert "raw.reading_log: snapshot 2026-11-30, 1 rows" in outputs[0]
    assert query(data / "shelf_signal.duckdb", "select count(*) from raw.ratings") == [(2,)]


def test_ingest_converts_the_published_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    for snapshot in (OCT, NOV):  # a newer dump is on disk than the one published
        write_dump(data / "raw", "ratings", snapshot, RATINGS)
        write_dump(data / "raw", "reading-log", snapshot, READING_LOG)
    monkeypatch.setattr(dl, "download", fake_download({"ratings": OCT, "reading-log": OCT}))
    result = ig.ingest(data)
    assert [r.rows for r in result.loads] == [{OCT: 2}, {OCT: 1}]


def test_ingest_refuses_mixed_snapshots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dl, "download", fake_download({"ratings": NOV, "reading-log": OCT}))
    with pytest.raises(ig.IngestError, match="different snapshots"):
        ig.ingest(tmp_path / "data")


@pytest.mark.parametrize(
    ("module", "name", "error"),
    [
        (dl, "download", dl.DownloadError("boom")),
        (cv, "convert", cv.ConvertError("boom")),
        (ld, "load", ld.LoadError("boom")),
    ],
    ids=["download", "convert", "load"],
)
def test_cli_ingest_names_the_failed_step_and_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, module, name: str, error: Exception
) -> None:
    called = []
    steps = [(dl, "download"), (cv, "convert"), (ld, "load")]
    monkeypatch.setattr(dl, "download", fake_download({"ratings": NOV, "reading-log": NOV}))
    real_download = dl.download
    for mod, step in steps:

        def run(*args, _step: str = step, **kwargs):
            called.append(_step)
            if _step == name:
                raise error
            return real_download(**kwargs) if _step == "download" else []

        monkeypatch.setattr(mod, step, run)
    assert main(["ingest", "--data-dir", str(tmp_path)]) == 1
    assert f"ingest failed at {name}: boom" in capsys.readouterr().err
    order = [step for _, step in steps]
    assert called == order[: order.index(name) + 1]
