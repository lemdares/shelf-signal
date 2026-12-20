"""Shared reading of the downloaded dumps, used by `profile` and `convert`.

Both steps must find and split the files in exactly the same way, so the profile
describes what the conversion actually reads. `load` only uses the DuckDB connection
and the error text from here.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb

from shelf_signal.download import FILENAME_RE

# Third column differs per dataset (spec section 3).
VALUE_COLUMN = {"ratings": "rating", "reading-log": "shelf"}


class DumpError(Exception):
    """Raised when a dump is missing, empty or cannot be read."""


def find_dump(raw_dir: Path, dataset: str, snapshot: dt.date | None = None) -> tuple[Path, dt.date]:
    """Return the dated dump for a dataset: the given snapshot, or the latest one.

    Only files matching the dated filename pattern count, so leftover temporary
    files from an interrupted download are never read (spec section 4).
    """
    found: dict[dt.date, Path] = {}
    for path in raw_dir.glob(f"ol_dump_{dataset}_*.txt.gz"):
        match = FILENAME_RE.fullmatch(path.name)
        if match and match.group(1) == dataset:
            try:
                found[dt.date.fromisoformat(match.group(2))] = path
            except ValueError:
                continue
    if not found:
        raise DumpError(f"no {dataset} dump in {raw_dir}; run `shelf-signal download` first")
    if snapshot is None:
        snapshot = max(found)
    if snapshot not in found:
        raise DumpError(f"no {dataset} dump for snapshot {snapshot} in {raw_dir}")
    return found[snapshot], snapshot


def find_snapshot(
    datasets: tuple[str, ...], raw_dir: Path, snapshot: dt.date | None = None
) -> tuple[dt.date, list[Path]]:
    """Find one dump per dataset, all from the same snapshot."""
    found = [find_dump(raw_dir, ds, snapshot) for ds in datasets]
    snapshots = {snap for _, snap in found}
    if len(snapshots) != 1:
        raise DumpError(
            f"latest dumps are from different snapshots {sorted(snapshots)}; pass --snapshot"
        )
    return snapshots.pop(), [path for path, _ in found]


def connect(temp_dir: Path, database: Path | None = None) -> duckdb.DuckDBPyConnection:
    """DuckDB with no extension downloads and locked settings; in memory without a database.

    If DuckDB runs short of memory it spills raw data to temp_dir, which stays
    under the git-ignored data/.
    """
    return duckdb.connect(
        ":memory:" if database is None else str(database),
        config={
            "temp_directory": str(temp_dir),
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "lock_configuration": True,
        },
    )


def read_raw(con: duckdb.DuckDBPyConnection, path: Path) -> int:
    """Load a dump into table `dump`, all text, and return the number of rejected lines.

    Columns: work_key, edition_key, value, date. The third column is called `value`
    here; callers use the real name. `\\N` becomes NULL. Lines with the wrong number
    of columns go to table `rejects` instead.
    """
    # DuckDB keeps the rejects tables between reads, so clear them for each file.
    for table in ("dump", "rejects", "reject_scans"):
        con.execute(f"drop table if exists {table}")
    con.execute(
        """
        create table dump as
        select * from read_csv(
            $path,
            delim = '\t', header = false, quote = '', escape = '', nullstr = '\\N',
            auto_detect = false,
            columns = {'work_key': 'VARCHAR', 'edition_key': 'VARCHAR',
                       'value': 'VARCHAR', 'date': 'VARCHAR'},
            store_rejects = true, rejects_table = 'rejects', rejects_scan = 'reject_scans'
        )
        """,
        {"path": str(path)},
    )
    # DuckDB writes one reject entry per bad column, so a line missing two columns
    # appears twice. Count distinct lines.
    return con.execute("select count(distinct line) from rejects").fetchone()[0]


def duckdb_error(exc: duckdb.Error, action: str = "read a dump") -> str:
    """Error text safe to print: type and first line only.

    Later lines of DuckDB errors can quote a line from the dump.
    """
    first_line = str(exc).splitlines()[0] if str(exc) else ""
    return f"DuckDB could not {action}: {type(exc).__name__}: {first_line}"
