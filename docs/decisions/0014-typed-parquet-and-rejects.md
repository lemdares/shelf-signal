# 0014: Types are set when writing Parquet, and bad lines are skipped and counted

Status: Accepted
Date: 2026-12-18

## Context
The dumps are text: every field, including ratings and dates, is a string, and `\N` marks a missing value. Somewhere between the raw `.gz` file and the dbt marts these must become typed values, and the pipeline needs a rule for lines that cannot be read or converted. The 2026-11-30 snapshot has none ([profile](../profiling/2026-11-30.md)), but the data is editable by anyone and the monthly run will be unattended (milestone 3).

## Options
Where to set types:
- When writing Parquet. Parquet holds typed columns; dbt staging only renames and documents.
- In dbt staging. Parquet is an exact text copy of the dump; dbt casts and tests.

What to do with a line that has the wrong number of columns or a value that does not convert:
- Skip it, count it and log it, and keep going.
- Fail the run on any such line.
- Skip up to a set share and fail above it.

## Decision
Types are set when writing Parquet: rating as `TINYINT`, date as `DATE`, and `\N` as NULL. The exact copy is the raw `.gz` file, which stays in `data/raw/`; a wrong cast is fixed by converting again. A value converts only if its text has the expected form (plain digits that fit `TINYINT` for a rating, `YYYY-MM-DD` from year 0001 for a date), because DuckDB's own cast would quietly turn `4.6` into 5 and drop the time from a timestamp. Ranges and accepted shelves stay with the dbt tests.

Lines that cannot be read or converted are skipped, counted per cause and logged. A dump with no valid rows fails.

## Consequences
Parquet files are typed and the same types reach every later step. A single bad line never blocks a monthly run. A partial format change (for example 30% of lines rejected) is logged but does not stop the run; if that becomes a real risk, a limit can be added. Missing values are not rejected here, so dbt `not_null` tests decide which columns must be present.
