"""Make the Parquet files queryable in data/shelf_signal.duckdb (milestone 1).

The database holds one view per dataset in schema `raw`: a saved query over the Parquet
files of all snapshots, not a copy of the rows. DuckDB adds `snapshot_date` from the
folder name (hive partitioning).

Views use the absolute path of the Parquet folder (ADR 0015), so they work from any
current directory. After moving the project, run `load` again.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from pathlib import Path

import duckdb

from shelf_signal.convert import PARQUET_FILE, VALUE_TYPE
from shelf_signal.download import DEFAULT_DATASETS
from shelf_signal.dumps import VALUE_COLUMN, connect, duckdb_error

log = logging.getLogger(__name__)

SCHEMA = "raw"
VIEW_NAME = {"ratings": "ratings", "reading-log": "reading_log"}
PARTITION_PREFIX = "snapshot_date="


class LoadError(Exception):
    """Raised when the Parquet files are missing, unexpected or cannot be loaded."""


@dataclass
class LoadResult:
    """One view and its row count per snapshot, oldest first."""

    dataset: str
    view: str
    rows: dict[dt.date, int]


def expected_columns(dataset: str) -> list[tuple[str, str]]:
    """Column names and types that `convert` writes for a dataset."""
    return [
        ("work_key", "VARCHAR"),
        ("edition_key", "VARCHAR"),
        (VALUE_COLUMN[dataset], VALUE_TYPE[dataset]),
        ("date", "DATE"),
    ]


def find_partitions(parquet_dir: Path, dataset: str) -> dict[dt.date, Path]:
    """Return the Parquet file of every snapshot; fail on a folder that is not usable."""
    found: dict[dt.date, Path] = {}
    for folder in sorted((parquet_dir / dataset).glob(f"{PARTITION_PREFIX}*")):
        text = folder.name.removeprefix(PARTITION_PREFIX)
        try:
            snapshot = dt.date.fromisoformat(text)
        except ValueError:
            snapshot = None
        # fromisoformat also accepts 20261130; only the form `convert` writes is valid.
        if snapshot is None or snapshot.isoformat() != text:
            raise LoadError(f"unexpected folder name: {folder}")
        file = folder / PARQUET_FILE
        if not file.is_file():
            raise LoadError(f"{folder} has no {PARQUET_FILE}; run `shelf-signal convert` again")
        found[snapshot] = file
    if not found:
        raise LoadError(f"no {dataset} Parquet in {parquet_dir}; run `shelf-signal convert` first")
    return found


def check_file(con: duckdb.DuckDBPyConnection, file: Path, dataset: str) -> int:
    """Return the row count; fail on unexpected columns or types, or on an empty file.

    Checked per file, because a view over several files takes its columns from the first.
    """
    actual = con.execute(
        "select column_name, column_type"
        " from (describe select * from read_parquet($p, hive_partitioning = false))",
        {"p": str(file)},
    ).fetchall()
    if actual != expected_columns(dataset):
        raise LoadError(f"{file} has columns {actual}, expected {expected_columns(dataset)}")
    rows = con.execute("select count(*) from read_parquet($p)", {"p": str(file)}).fetchone()[0]
    if rows == 0:
        raise LoadError(f"{file} has no rows")
    return rows


def _view_sql(parquet_dir: Path, dataset: str) -> str:
    """SQL that creates the view. DuckDB does not accept parameters in a view, so the
    path is written into the SQL with its quotes escaped."""
    pattern = parquet_dir / dataset / f"{PARTITION_PREFIX}*" / PARQUET_FILE
    quoted = str(pattern).replace("'", "''")
    columns = ", ".join(name for name, _ in expected_columns(dataset))
    return f"""
        create or replace view {SCHEMA}.{VIEW_NAME[dataset]} as
        select {columns}, snapshot_date
        from read_parquet('{quoted}', hive_partitioning = true,
                          hive_types = {{'snapshot_date': DATE}})
    """


def _load_dataset(
    con: duckdb.DuckDBPyConnection, parquet_dir: Path, dataset: str, expected: dict[dt.date, int]
) -> LoadResult:
    """Create one view and check that it returns the rows of the checked files."""
    con.execute(_view_sql(parquet_dir, dataset))
    view = f"{SCHEMA}.{VIEW_NAME[dataset]}"
    rows = dict(
        con.execute(f"select snapshot_date, count(*) from {view} group by 1 order by 1").fetchall()
    )
    # The view finds its files by pattern, not from our list, so compare the two.
    if rows != expected:
        raise LoadError(f"{view} returns {_counts(rows)}, but the files hold {_counts(expected)}")
    for snapshot, count in rows.items():
        log.info("%s %s: %d rows", view, snapshot, count)
    return LoadResult(dataset=dataset, view=view, rows=rows)


def _counts(rows: dict[dt.date, int]) -> str:
    return ", ".join(f"{snapshot}: {n} rows" for snapshot, n in rows.items()) or "no rows"


def load(
    datasets: tuple[str, ...] = DEFAULT_DATASETS,
    parquet_dir: Path = Path("data/parquet"),
    database: Path = Path("data/shelf_signal.duckdb"),
    temp_dir: Path = Path("data/tmp"),
) -> list[LoadResult]:
    """Create or replace the views, all in one transaction: either all change or none."""
    parquet_dir = parquet_dir.resolve()
    if any(char in str(parquet_dir) for char in "*?[\\"):
        raise LoadError(f"{parquet_dir} contains *, ?, [ or \\, which DuckDB reads as a pattern")
    try:
        partitions = {ds: find_partitions(parquet_dir, ds) for ds in datasets}
        database.parent.mkdir(parents=True, exist_ok=True)
        with connect(temp_dir, database) as con:
            expected = {
                ds: {snapshot: check_file(con, file, ds) for snapshot, file in files.items()}
                for ds, files in partitions.items()
            }
            con.begin()
            try:
                con.execute(f"create schema if not exists {SCHEMA}")
                results = [
                    _load_dataset(con, parquet_dir, ds, counts) for ds, counts in expected.items()
                ]
                con.commit()
            except BaseException:
                con.rollback()
                raise
            return results
    except duckdb.Error as exc:
        raise LoadError(duckdb_error(exc, f"create the views in {database}")) from exc
    except OSError as exc:
        raise LoadError(f"file error: {exc}") from exc
