# 0001: DuckDB and dbt Core

Status: Accepted
Date: 2026-12-13

## Context
The project runs on one computer with no paid infrastructure, and must show analytics engineering skills.

## Options
- DuckDB with dbt Core: free, local, no server
- Postgres with dbt Core: familiar, but needs a server and is slower for analytics
- Cloud warehouse: common in job ads, but costs money and complicates setup for readers

## Decision
DuckDB with dbt Core.

## Consequences
Anyone can clone and run it. It does not show cloud warehouse experience. Revisit after version 1.
