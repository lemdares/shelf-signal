# 0015: Views in schema `raw` use absolute paths

Status: Accepted
Date: 2026-12-20

## Context
`data/shelf_signal.duckdb` holds one view per dataset over the Parquet files (spec section 4). A view stores the path of its files as text, and DuckDB resolves a relative path against the current directory of whoever runs the query. Tested with DuckDB 2.0.1: a view over `data/parquet/...` works from the repository root and fails with "No files found" from any other folder. dbt will use the same database file, probably from `dbt/`, and creates its own tables in it.

## Options
Path in the view:
- Absolute: works from any folder, but breaks when the project moves or is mounted at another path, for example in Docker.
- Relative: survives a move, but every tool must start from the repository root.

Place of the views:
- Schema `raw`: ingested data is visibly apart from dbt models and maps to a dbt source.
- Default schema `main`: shorter names, mixed with what dbt builds.

## Decision
Absolute paths, and schema `raw`: `raw.ratings` and `raw.reading_log`.

## Consequences
Queries work from any folder. After moving the project, or inside a container with another path, `shelf-signal load` must run again there; it copies no data. The database file is therefore tied to one machine and path, which is fine because it is never committed and can always be rebuilt.
