# 0002: Airflow for orchestration

Status: Accepted
Date: 2026-12-13

## Context
Monthly ingestion and dbt runs need scheduling, retries and visible run history.

## Options
- Airflow in Docker: widely known, heavier to run
- Dagster: good dbt integration, less familiar
- GitHub Actions schedule or cron: simplest, shows little orchestration skill

## Decision
Airflow in Docker.

## Consequences
More setup for a small pipeline. Scheduled runs only happen while the computer and Docker are running.
