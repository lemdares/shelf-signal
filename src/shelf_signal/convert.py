"""Convert the downloaded dumps to typed Parquet, one partition per snapshot (milestone 1).

Output: data/parquet/<dataset>/snapshot_date=YYYY-MM-DD/data.parquet. The snapshot
date is not stored in the file; DuckDB reads it from the folder name (hive
partitioning), as spec section 4 says.

Types are set here, not in dbt (ADR 0014): the raw .gz files stay in data/raw/ as the
exact copy, so a wrong cast is fixed by converting again. A line that cannot be read
or converted is skipped and counted, not written (ADR 0014).

Re-running a snapshot replaces its partition. The new file is written and checked in
a temporary folder first, so a failed run leaves the old partition as it was.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

import duckdb

from shelf_signal.download import DEFAULT_DATASETS
from shelf_signal.dumps import (
    VALUE_COLUMN,
    DumpError,
    connect,
    duckdb_error,
    find_snapshot,
    read_raw,
)

log = logging.getLogger(__name__)

# Parquet type of the third column (spec section 3: ratings are integers 1 to 5).
VALUE_TYPE = {"ratings": "TINYINT", "reading-log": "VARCHAR"}
# When a present value counts as convertible. DuckDB's own cast is lenient: it turns
# "4.6" into 5 and drops the time from "2021-05-06T10:00". The format is checked first,
# so such values are rejected instead of silently changed. Ranges (rating 1 to 5) and
# accepted shelves are checked by dbt tests (spec section 5), not here.
VALUE_OK = {
    "ratings": "regexp_full_match(value, '[0-9]+') and try_cast(value as tinyint) is not null",
    "reading-log": "true",
}
# Year 0000 matches the pattern but DuckDB reads it as 1 BC, so it is rejected too.
# coalesce: for an impossible date such as 2021-13-40 the comparison is NULL, and
# `not NULL` is NULL, which would hide the row from the reject counts.
DATE_OK = (
    "regexp_full_match(date, '[0-9]{4}-[0-9]{2}-[0-9]{2}')"
    " and coalesce(try_cast(date as date) >= date '0001-01-01', false)"
)
TMP_DIR_NAME = ".tmp"
PARQUET_FILE = "data.parquet"


class ConvertError(DumpError):
    """Raised when a dump cannot be converted."""


@dataclass
class ConvertResult:
    """Counts for one converted dump.

    - lines_in: lines read from the dump (valid rows plus malformed lines).
    - malformed_lines: lines DuckDB could not split into 4 columns (its rejects table).
    - unconvertible: rows skipped because a value did not convert, per column
      (a row with two bad values counts once in each column).
    - rows_out: rows written to Parquet.
    """

    dataset: str
    snapshot: dt.date
    path: Path
    lines_in: int
    malformed_lines: int
    unconvertible: dict[str, int]
    rows_out: int

    @property
    def rejected(self) -> int:
        """Lines read but not written: malformed lines plus rows with a bad value."""
        return self.lines_in - self.rows_out


def partition_dir(out_dir: Path, dataset: str, snapshot: dt.date) -> Path:
    """Folder of one snapshot of one dataset (hive layout)."""
    return out_dir / dataset / f"snapshot_date={snapshot.isoformat()}"


def _typed_select(dataset: str) -> str:
    """Rows of `dump` with typed columns, keeping only rows whose values all convert.

    A missing value (\\N) stays NULL and is not a conversion failure; dbt tests decide
    which columns must not be NULL. try_cast in the select list means a filter that
    the optimizer runs late can never turn into a cast error.
    """
    value_column = VALUE_COLUMN[dataset]
    value_type = VALUE_TYPE[dataset]
    return f"""
        select work_key, edition_key,
               try_cast(value as {value_type}) as {value_column},
               try_cast(date as date) as date
        from dump
        where (value is null or ({VALUE_OK[dataset]}))
          and (date is null or ({DATE_OK}))
    """


def convert_dataset(
    con: duckdb.DuckDBPyConnection, path: Path, dataset: str, snapshot: dt.date, out_dir: Path
) -> ConvertResult:
    """Write one dump to its partition, replacing any earlier version of it."""
    malformed = read_raw(con, path)
    rows_read = con.execute("select count(*) from dump").fetchone()[0]
    value_bad = f"(value is not null and not ({VALUE_OK[dataset]}))"
    date_bad = f"(date is not null and not ({DATE_OK}))"
    bad_value, bad_date, bad_rows = con.execute(
        f"select count(*) filter (where {value_bad}), count(*) filter (where {date_bad}),"
        f" count(*) filter (where {value_bad} or {date_bad}) from dump"
    ).fetchone()
    # Counted from the reject conditions, not from the select that writes the file, so
    # a select that wrongly drops good rows fails the check below.
    expected = rows_read - bad_rows
    unconvertible = {VALUE_COLUMN[dataset]: bad_value, "date": bad_date}

    tmp_root = out_dir / TMP_DIR_NAME
    staging = tmp_root / f"{dataset}_{snapshot.isoformat()}_{uuid.uuid4().hex}"
    staging.mkdir(parents=True)
    try:
        staged_file = staging / PARQUET_FILE
        con.execute(
            f"copy ({_typed_select(dataset)}) to $p (format parquet, compression zstd)",
            {"p": str(staged_file)},
        )
        rows_out = con.execute(
            "select count(*) from read_parquet($p)", {"p": str(staged_file)}
        ).fetchone()[0]
        if rows_out != expected:
            raise ConvertError(f"{dataset}: wrote {rows_out} rows, expected {expected}")
        if rows_out == 0:
            raise ConvertError(
                f"{path.name} has no valid rows ({malformed} malformed lines,"
                f" {rows_read} rows with values that do not convert)"
            )
        target = partition_dir(out_dir, dataset, snapshot)
        _swap_in(staging, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    result = ConvertResult(
        dataset=dataset,
        snapshot=snapshot,
        path=target / PARQUET_FILE,
        lines_in=rows_read + malformed,
        malformed_lines=malformed,
        unconvertible=unconvertible,
        rows_out=rows_out,
    )
    log.info(
        "%s %s: %d lines in, %d rows out, %d rejected (%d malformed, unconvertible %s)",
        dataset,
        snapshot,
        result.lines_in,
        result.rows_out,
        result.rejected,
        malformed,
        unconvertible,
    )
    return result


def _swap_in(staging: Path, target: Path) -> None:
    """Replace target with the staged partition.

    The old partition is moved aside before the new one is moved in. If moving the
    new one in fails, the old one is moved back. A crash between the two renames
    leaves the partition missing (re-run to rebuild it), never half written.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    new = staging / "new"
    new.mkdir()
    (staging / PARQUET_FILE).rename(new / PARQUET_FILE)
    old = staging / "old"
    if target.exists():
        target.rename(old)
    try:
        new.rename(target)
    except OSError:
        if old.exists():
            old.rename(target)
        raise


def remove_stale_tmp(out_dir: Path, datasets: tuple[str, ...]) -> None:
    """Delete temporary folders of these datasets left by a run that was killed outright.

    Only names this module creates are touched, and only for the datasets being
    converted, so a run of another dataset is left alone. A symlinked .tmp is refused,
    because following it would delete files outside out_dir. Two runs of the same
    dataset at the same time are not supported (spec section 4).
    """
    tmp_root = out_dir / TMP_DIR_NAME
    if tmp_root.is_symlink():
        raise ConvertError(f"{tmp_root} is a symlink; remove it and re-run")
    if not tmp_root.is_dir():
        return
    pattern = re.compile(
        rf"({'|'.join(map(re.escape, datasets))})_[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}_[0-9a-f]{{32}}"
    )
    for leftover in tmp_root.iterdir():
        if not pattern.fullmatch(leftover.name):
            continue
        log.info("removing leftover temporary folder %s", leftover)
        if leftover.is_symlink() or not leftover.is_dir():
            leftover.unlink()  # removes the link itself, never its target
        else:
            shutil.rmtree(leftover)


def convert(
    datasets: tuple[str, ...] = DEFAULT_DATASETS,
    raw_dir: Path = Path("data/raw"),
    out_dir: Path = Path("data/parquet"),
    snapshot: dt.date | None = None,
    temp_dir: Path = Path("data/tmp"),
) -> list[ConvertResult]:
    """Convert each dataset of one snapshot to Parquet."""
    try:
        snap, paths = find_snapshot(datasets, raw_dir, snapshot)
    except DumpError as exc:
        raise ConvertError(str(exc)) from exc
    try:
        remove_stale_tmp(out_dir, datasets)
    except OSError as exc:
        raise ConvertError(f"file error: {exc}") from exc
    con = connect(temp_dir)
    try:
        return [
            convert_dataset(con, path, ds, snap, out_dir)
            for path, ds in zip(paths, datasets, strict=True)
        ]
    except duckdb.Error as exc:
        raise ConvertError(duckdb_error(exc, "convert a dump")) from exc
    except OSError as exc:
        raise ConvertError(f"file error: {exc}") from exc
    finally:
        con.close()
