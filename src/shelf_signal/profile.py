"""Profile the downloaded dumps (milestone 1): counts, keys, dates and value distributions.

DuckDB reads the gzip files directly. Every column is read as text, so bad values
are counted instead of being converted or dropped silently, and rows with the
wrong number of columns go to a rejects table that is counted.

The report contains aggregate numbers only, never individual rows, because the
dumps have no stated licence (spec section 3: do not republish raw data).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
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

# Expected values (spec section 3). Only these are named in the public report; anything
# else is summarised as a count, so raw text from a malformed dump is never published.
KNOWN_VALUES = {
    "ratings": ("1", "2", "3", "4", "5"),
    "reading-log": ("Already Read", "Currently Reading", "Stopped Reading", "Want to Read"),
}
WORK_KEY_RE = r"/works/OL[0-9]+W"
EDITION_KEY_RE = r"/books/OL[0-9]+M"
ISO_DATE_RE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"


class ProfileError(DumpError):
    """Raised when a dump is missing or cannot be profiled."""


@dataclass
class DatasetProfile:
    """Aggregate numbers for one dump. Fields that need explaining:

    - rejected_rows: lines DuckDB could not split into exactly 4 columns.
    - nulls: values written as \\N in the dump, per column.
    - bad_edition_keys: edition keys present but not shaped like /books/OL...M
      (a missing edition is counted in nulls, not here).
    - duplicate_rows: extra copies of identical rows (a row seen 3 times adds 2).
    - invalid_dates: dates that are not real calendar dates; non_iso_dates: dates
      not written exactly as YYYY-MM-DD.
    - value_counts: rows per expected value; other_values / other_rows: how many
      other distinct values and rows there were (never their text).
    """

    dataset: str
    path: Path
    rows: int
    rejected_rows: int
    rejected_by_type: dict[str, int]
    nulls: dict[str, int]
    distinct_works: int
    distinct_editions: int
    bad_work_keys: int
    bad_edition_keys: int
    duplicate_rows: int
    min_date: str | None
    max_date: str | None
    invalid_dates: int
    non_iso_dates: int
    rows_per_year: dict[str, int]
    value_column: str
    value_counts: dict[str, int] = field(default_factory=dict)
    other_values: int = 0
    other_rows: int = 0


def profile_dataset(con: duckdb.DuckDBPyConnection, path: Path, dataset: str) -> DatasetProfile:
    """Compute every metric for one dump with SQL over the loaded `dump` table."""
    value_column = VALUE_COLUMN[dataset]
    rejected = read_raw(con, path)

    def one(sql: str, params: dict | None = None):
        return con.execute(sql, params or {}).fetchone()

    # Per error type, also counted as distinct lines (see read_raw).
    rejected_by_type = dict(
        con.execute(
            "select error_type::varchar, count(distinct line) from rejects group by 1 order by 1"
        ).fetchall()
    )
    rows = one("select count(*) from dump")[0]
    if rows == 0:
        raise ProfileError(f"{path.name} has no valid rows ({rejected} rejected)")
    nulls_row = one(
        "select count(*) filter (where work_key is null),"
        " count(*) filter (where edition_key is null),"
        " count(*) filter (where value is null),"
        " count(*) filter (where date is null) from dump"
    )
    distinct_works, distinct_editions = one(
        "select count(distinct work_key), count(distinct edition_key) from dump"
    )
    bad_work_keys, bad_edition_keys = one(
        "select count(*) filter (where work_key is null or not regexp_full_match(work_key, $w)),"
        " count(*) filter (where edition_key is not null"
        "   and not regexp_full_match(edition_key, $e)) from dump",
        {"w": WORK_KEY_RE, "e": EDITION_KEY_RE},
    )
    # Extra copies of identical rows: a row appearing 3 times counts as 2. Without a
    # user ID these may be different people, so they are reported, not called errors.
    duplicate_rows = one(
        "select coalesce(sum(n - 1), 0) from (select count(*) as n from dump"
        " group by work_key, edition_key, value, date having count(*) > 1)"
    )[0]
    min_date, max_date, invalid_dates, non_iso_dates = one(
        "select min(try_cast(date as date))::varchar, max(try_cast(date as date))::varchar,"
        " count(*) filter (where date is not null and try_cast(date as date) is null),"
        " count(*) filter (where date is not null and not regexp_full_match(date, $iso))"
        " from dump",
        {"iso": ISO_DATE_RE},
    )
    rows_per_year = dict(
        con.execute(
            "select coalesce(year(try_cast(date as date))::varchar, 'invalid or missing'),"
            " count(*) from dump group by 1 order by 1"
        ).fetchall()
    )
    known = list(KNOWN_VALUES[dataset])
    value_counts = {value: 0 for value in known}
    value_counts.update(
        con.execute(
            "select value, count(*) from dump where list_contains($known, value) group by 1",
            {"known": known},
        ).fetchall()
    )
    other_values, other_rows = one(
        "select count(distinct value), count(*) from dump"
        " where value is not null and not list_contains($known, value)",
        {"known": known},
    )
    return DatasetProfile(
        dataset=dataset,
        path=path,
        rows=rows,
        rejected_rows=rejected,
        rejected_by_type=rejected_by_type,
        nulls=dict(zip(("work_key", "edition_key", value_column, "date"), nulls_row, strict=True)),
        distinct_works=distinct_works,
        distinct_editions=distinct_editions,
        bad_work_keys=bad_work_keys,
        bad_edition_keys=bad_edition_keys,
        duplicate_rows=int(duplicate_rows),
        min_date=min_date,
        max_date=max_date,
        invalid_dates=invalid_dates,
        non_iso_dates=non_iso_dates,
        rows_per_year=rows_per_year,
        value_column=value_column,
        value_counts=value_counts,
        other_values=other_values,
        other_rows=other_rows,
    )


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.2f}%" if whole else "n/a"


def render_markdown(snapshot: dt.date, profiles: list[DatasetProfile]) -> str:
    """Report with aggregate numbers only; no individual rows."""
    out = [
        f"# Profile of the {snapshot.isoformat()} snapshot",
        "",
        "Generated by `shelf-signal profile`. Aggregate numbers only; no rows from the dumps.",
        "",
        "Identical rows share work, edition, value and date. The dumps have no user ID,",
        "so these may be different people rather than duplicates.",
        "",
    ]
    for p in profiles:
        out += [
            f"## {p.dataset}",
            "",
            f"File: `{p.path.name}`",
            "",
            "| Measure | Value |",
            "|---------|-------|",
            f"| Rows | {p.rows:,} |",
            f"| Rejected rows (malformed lines) | {p.rejected_rows:,} |",
        ]
        out += [f"| Rejected: {kind} | {n:,} |" for kind, n in p.rejected_by_type.items()]
        out += [
            f"| Distinct works | {p.distinct_works:,} |",
            f"| Distinct editions | {p.distinct_editions:,} |",
            f"| Malformed work keys | {p.bad_work_keys:,} |",
            f"| Malformed edition keys | {p.bad_edition_keys:,} |",
            f"| Identical rows (extra copies) | {p.duplicate_rows:,}"
            f" ({_pct(p.duplicate_rows, p.rows)}) |",
            f"| Date range | {p.min_date} to {p.max_date} |",
            f"| Invalid dates | {p.invalid_dates:,} |",
            f"| Dates not written as YYYY-MM-DD | {p.non_iso_dates:,} |",
        ]
        out += [f"| Missing {col} | {n:,} ({_pct(n, p.rows)}) |" for col, n in p.nulls.items()]
        out += ["", f"### {p.value_column} values", "", "| Value | Rows | Share |", "|---|---|---|"]
        out += [f"| {v} | {n:,} | {_pct(n, p.rows)} |" for v, n in p.value_counts.items()]
        out.append(
            f"| Other ({p.other_values:,} distinct, not listed) | {p.other_rows:,}"
            f" | {_pct(p.other_rows, p.rows)} |"
        )
        out += ["", "### Rows per year", "", "| Year | Rows |", "|---|---|"]
        out += [f"| {y} | {n:,} |" for y, n in p.rows_per_year.items()]
        out.append("")
    return "\n".join(out)


def profile(
    datasets: tuple[str, ...] = DEFAULT_DATASETS,
    raw_dir: Path = Path("data/raw"),
    out_dir: Path = Path("docs/profiling"),
    snapshot: dt.date | None = None,
    temp_dir: Path = Path("data/tmp"),
) -> tuple[Path, list[DatasetProfile]]:
    """Profile each dataset from one snapshot and write docs/profiling/<snapshot>.md."""
    try:
        snap, paths = find_snapshot(datasets, raw_dir, snapshot)
    except DumpError as exc:
        raise ProfileError(str(exc)) from exc
    con = connect(temp_dir)
    try:
        profiles = [
            profile_dataset(con, path, ds) for path, ds in zip(paths, datasets, strict=True)
        ]
    except duckdb.Error as exc:
        raise ProfileError(duckdb_error(exc)) from exc
    finally:
        con.close()
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"{snap.isoformat()}.md"
    report.write_text(render_markdown(snap, profiles), encoding="utf-8")
    return report, profiles
