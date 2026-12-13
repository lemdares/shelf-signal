# 0010: Separate marts-only database for the agent

Status: Accepted
Date: 2026-12-13

## Context
[ADR 0005](0005-agent-reads-marts-only.md) limits the agent to read-only access to marts, and spec section 6 requires external file and network access to be disabled. Two problems follow:
- DuckDB has no per-schema permissions, so a read-only connection to the main database can still read staging and raw data.
- With external access disabled, DuckDB cannot read Parquet files, so marts that are views over Parquet would stop working.

## Options
- One shared database, rely on SQL checks: simplest, but a parsing mistake exposes every table
- SQL parsing only, with marts as views: breaks once external access is disabled
- Marts materialised as tables and copied into a separate `data/agent.duckdb`, plus SQL parsing: two layers of protection

## Decision
dbt materialises marts as tables. After `dbt build`, the marts are copied into `data/agent.duckdb`, which contains nothing else. The agent's query runner then applies these rules:
- **Database file:** `agent.duckdb` is built under a temporary name and renamed into place only when complete. A test checks that its tables are exactly the mart allowlist.
- **Connection:** read-only, with `enable_external_access=false` and `lock_configuration=true` set in the connection config at connect time, plus `memory_limit` and `threads` limits.
- **Parsing:** exactly one `SELECT` statement. After CTE names are resolved, every table reference must be an allowlisted mart table. Table functions (such as `read_csv`, `read_parquet`, `glob`, `duckdb_*()`) and string-literal table references are rejected.
- **Limits:** the timeout is enforced with `connection.interrupt()` from a timer, because DuckDB has no statement timeout. The row limit is enforced with `fetchmany(limit + 1)`, not by rewriting the SQL.
- **Untrusted results:** query results come from data anyone can edit on Open Library. The model gets no tool other than this runner, and control characters are stripped before printing.

## Consequences
Even a query that slips past the parser can only see marts. The pipeline gains one copy step, and `data/agent.duckdb` must be rebuilt after each `dbt build`. Marts use more disk space as tables. This refines ADR 0005; it does not replace it.
