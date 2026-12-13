# Spec: Shelf Signal

Version 0.2, 2026-12-13. Implements [intent.md](intent.md). Update this file in the same pull request as any change in behaviour.

## 1. Architecture

```
Open Library dumps ─┐
                    ├─> ingest (Python) ─> Parquet ─> dbt on DuckDB ─> marts ─> agent (CLI)
Goodreads CSV ──────┘
                         Airflow runs ingest and dbt monthly
```

## 2. Stack

| Part | Choice |
|------|--------|
| Language | Python 3.12 |
| Package manager | uv, with `uv.lock` committed ([ADR 0007](docs/decisions/0007-uv-and-python-3-12.md)) |
| Storage and query engine | Parquet files and DuckDB |
| Transformation | dbt Core with dbt-duckdb |
| Orchestration | Airflow in Docker |
| CI | GitHub Actions |
| Agent | Python CLI calling a model API (Claude), model name set in `.env` |
| Quality | pytest, ruff, dbt tests |

Pin exact versions when the project is set up, not from memory.

## 3. Sources

### Open Library dumps (monthly)
| Dataset | URL | Columns |
|---------|-----|---------|
| Ratings | https://openlibrary.org/data/ol_dump_ratings_latest.txt.gz | work key, edition key (optional), rating, date |
| Reading log | https://openlibrary.org/data/ol_dump_reading-log_latest.txt.gz | work key, edition key (optional), shelf, date |
| Works (about 2.9 GB) | https://openlibrary.org/data/ol_dump_works_latest.txt.gz | type, key, revision, last_modified, JSON |
| Authors (about 0.5 GB) | https://openlibrary.org/data/ol_dump_authors_latest.txt.gz | type, key, revision, last_modified, JSON |

Each `_latest` URL redirects to a dated file on archive.org, for example `ol_dump_2026-11-30/ol_dump_ratings_2026-11-30.txt.gz`. That date is the snapshot date ([ADR 0009](docs/decisions/0009-snapshot-date.md)). Downloads come only from `openlibrary.org` and `archive.org` over HTTPS.

Known limits:
- Ratings and reading log rows have **no user ID**. "People who liked X also liked Y" is not possible.
- Without user IDs, a "reader" is a shelf entry, not a person. Counts of readers are counts of shelf entries, and answers must say so.
- The download page does not list the shelf values. Profile them in milestone 1.
- The download page does not state a license. Do not republish raw data.

### Goodreads export
Stored at `data/private/goodreads_library_export.csv`, never committed.
Expected columns include Title, Author, ISBN13, My Rating, Date Read, Date Added and Exclusive Shelf. Verify against the real file.
Drop review text and private notes at ingest.

## 4. Ingestion
- Resolve the `_latest` redirect to get the dated filename and the snapshot date. If `data/raw/<dated filename>` already exists, skip the download.
- Write Parquet to `data/parquet/<dataset>/snapshot_date=YYYY-MM-DD/`.
- Each dump is a full snapshot. Re-running a snapshot replaces its partition and never appends.
- Load into DuckDB: `data/shelf_signal.duckdb` holds views over the Parquet files, one per dataset. Re-running rebuilds the views; row counts per snapshot stay the same.
- Keep only works and authors that appear in ratings or the reading log, plus works matched to my Goodreads export, and their authors.
- Log row counts in and out, and rejected rows.
- Fail loudly if a column is missing or a dataset is empty.

## 5. Data model

| Layer | Model | One row per |
|-------|-------|-------------|
| staging | `stg_ol__ratings` | rating record |
| staging | `stg_ol__reading_log` | shelf record |
| staging | `stg_ol__works` | work |
| staging | `stg_ol__authors` | author |
| staging | `stg_goodreads__library` | book in my export |
| intermediate | `int_work_authors` | work and author |
| intermediate | `int_goodreads_matched` | book in my export, with work key or null |
| marts | `dim_work` | work |
| marts | `dim_author` | author |
| marts | `fct_ratings` | rating |
| marts | `fct_shelf_entries` | shelf record |
| marts | `mart_work_popularity` | work |
| marts | `mart_author_monthly` | author and month |
| marts | `mart_my_library` | book in my export |
| marts | `mart_recommendations` | unread candidate work |

Tests: unique and not-null keys, relationships between facts and dimensions, rating within the observed scale, accepted shelf values.
Every mart model and column has a description, because the agent reads them.

### Goodreads matching
Match on ISBN13 first, then on normalised title and author. The works dump has no ISBNs, so the ISBN step looks up works through the Open Library API, with a local cache. The User-Agent contact details come from `.env` and are never committed. See [ADR 0006](docs/decisions/0006-goodreads-matching.md). Report the match rate in the README.

### Recommendations
Candidates are unread works that share an author or subject with books I rated 4 or 5. Rank them by rating count and average. Each row stores the reason it was picked. The agent explains the reason and does not invent one.

## 6. Agent
Usage: `shelf-signal ask "Which authors gained the most readers last year?"`

Steps: read mart descriptions, write SQL, check it, run it, answer, and show the SQL.

Safety rules ([ADR 0010](docs/decisions/0010-agent-database.md)):
- Marts are materialised as tables. After `dbt build`, they are copied into a separate `data/agent.duckdb` that contains only marts.
- The agent opens `data/agent.duckdb` read-only, with external file and network access disabled.
- SQL is parsed before it runs: exactly one `SELECT` statement, reading only mart tables
- Row limit and query timeout
- If the data cannot answer the question, say so
- Answers about "readers" say that they count shelf entries, not people
- API key in `.env`, never committed

## 7. Evaluation
- `eval/questions.yaml` holds 20 to 30 questions with reference SQL, including some that should be refused.
- Run against a fixed test dataset so the expected results do not change.
- A question passes when the agent's result set matches the reference:
  - Row order is ignored, unless the question asks for an order.
  - Floats are rounded to 2 decimal places before comparing.
  - Column names are not compared; column order and values are.
  - A question marked `should_refuse` passes only if the agent refuses. Any other question fails if it refuses.
- Target: 80% or better. Publish the real score, the model used and the date.

## 8. Orchestration and CI
- Airflow DAG: download, convert, `dbt build`. Monthly, with retries.
- CI on every pull request: ruff, pytest, a gitleaks secret scan, and from milestone 3 `dbt build` on the made-up sample data.
- Before each pull request, two local AI reviewers check quality and security. They are not part of CI. See [ADR 0008](docs/decisions/0008-pull-request-review.md).
- CI does not download full dumps or call the model API.

## 9. Repository layout

```
src/shelf_signal/   ingest and agent code
dbt/                dbt project
dags/               Airflow DAG
eval/               evaluation questions and runner
tests/              tests and made-up fixtures
docs/               decisions, milestones, journal
data/               local only, ignored by git
.github/            CI workflow and pull request template
.claude/agents/     local AI review prompts
```

## 10. Acceptance criteria

| Milestone | Accepted when |
|-----------|---------------|
| 1 Ingest | One command loads ratings and reading log into `data/shelf_signal.duckdb`. Running it twice gives the same row counts per snapshot. |
| 2 Model | `dbt build` passes. Goodreads match rate is reported. Lineage graph is in the README. |
| 3 Automate | The DAG succeeds end to end. CI is green on a pull request. |
| 4 Agent | The example questions in intent.md get answers. The eval score is recorded. |
| 5 Polish | A fresh clone works by following the README. |
