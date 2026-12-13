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
dbt materialises marts as tables. After `dbt build`, the marts are copied into `data/agent.duckdb`, which contains nothing else. The agent opens that file read-only with external access disabled, and checks each query before running it. Two layers: the SQL check limits what a query may read, and the separate file limits what any query can see.

The detailed rules are in spec section 6, so they can grow as the agent is built without a new ADR.

## Consequences
Even a query that slips past the parser can only see marts. The pipeline gains one copy step, and `data/agent.duckdb` must be rebuilt after each `dbt build`. Marts use more disk space as tables. This refines ADR 0005; it does not replace it.
