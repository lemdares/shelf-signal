# Decision records

One file per decision. Copy [0000-template.md](0000-template.md). Statuses: Proposed, Accepted, Superseded.

| ADR | Decision | Status |
|-----|----------|--------|
| [0001](0001-duckdb-and-dbt.md) | DuckDB and dbt Core | Accepted |
| [0002](0002-airflow.md) | Airflow for orchestration | Accepted |
| [0003](0003-monthly-dumps.md) | Monthly dumps as the main source | Accepted |
| [0004](0004-personal-data-stays-local.md) | Personal data stays local | Accepted |
| [0005](0005-agent-reads-marts-only.md) | Agent reads marts only | Accepted |
| [0006](0006-goodreads-matching.md) | How to match Goodreads books | Proposed |
| [0007](0007-uv-and-python-3-12.md) | uv and Python 3.12 | Accepted |
| [0008](0008-pull-request-review.md) | How pull requests are checked and reviewed | Accepted |
| [0009](0009-snapshot-date.md) | Snapshot date from the dated dump filename | Accepted |
| [0010](0010-agent-database.md) | Separate marts-only database for the agent | Accepted |
| [0011](0011-httpx.md) | httpx as the HTTP client | Accepted |
| [0012](0012-readers-definition.md) | Which shelves count as readers | Accepted |
| [0013](0013-identical-rows-kept.md) | Identical rows are kept | Accepted |
| [0014](0014-typed-parquet-and-rejects.md) | Types set when writing Parquet; bad lines skipped and counted | Accepted |
| [0015](0015-raw-views-absolute-paths.md) | Views in schema `raw` use absolute paths | Accepted |
