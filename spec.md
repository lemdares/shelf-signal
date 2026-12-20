# Spec: Shelf Signal

Version 0.6, 2026-12-20. Implements [intent.md](intent.md). Update this file in the same pull request as any change in behaviour, and bump the minor version with that pull request's date.

## 1. Architecture

```
Open Library dumps ─┐
                    ├─> ingest (Python) ─> Parquet ─> dbt on DuckDB ─> marts ─> agent.duckdb ─> agent (CLI)
Goodreads CSV ──────┘
                         Airflow runs the pipeline monthly (section 8)
```

## 2. Stack

| Part | Choice |
|------|--------|
| Language | Python 3.12 |
| Package manager | uv, with `uv.lock` committed ([ADR 0007](docs/decisions/0007-uv-and-python-3-12.md)) |
| HTTP client | httpx ([ADR 0011](docs/decisions/0011-httpx.md)) |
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

Each `_latest` URL redirects to a dated file on archive.org, for example `ol_dump_2026-11-30/ol_dump_ratings_2026-11-30.txt.gz`. That date is the snapshot date ([ADR 0009](docs/decisions/0009-snapshot-date.md)). Download rules are in section 4.

Known limits:
- Ratings and reading log rows have **no user ID**. "People who liked X also liked Y" is not possible.
- <a id="readers"></a>Without user IDs, a "reader" is a shelf entry, not a person. Counts of readers are counts of shelf entries, and answers must say so. A reader is an entry on Already Read, Currently Reading or Stopped Reading; Want to Read is counted separately as interest ([ADR 0012](docs/decisions/0012-readers-definition.md)).
- Shelf values: Want to Read, Already Read, Currently Reading, Stopped Reading. Ratings are integers from 1 to 5. Observed in the 2026-11-30 snapshot; numbers in [docs/profiling/](docs/profiling/2026-11-30.md).
- Identical rows (same work, edition, value and date) are kept: without a user ID they may be different people ([ADR 0013](docs/decisions/0013-identical-rows-kept.md)).
- The download page does not state a license. Do not republish raw data.

### Goodreads export
Stored at `data/private/goodreads_library_export.csv`, never committed.
Expected columns include Title, Author, ISBN13, My Rating, Date Read, Date Added and Exclusive Shelf. Verify against the real file.
Drop review text and private notes at ingest.

## 4. Ingestion
- Paths in this section are relative to the current directory; run commands from the repository root.
- Command: `shelf-signal download [ratings] [reading-log]` (default: both), saving to `data/raw/` or the directory given with `--raw-dir`. Works and authors are added in milestone 2.
- Download safety:
  - Follow redirects one hop at a time, at most 5 hops. Every hop must use HTTPS, and its host must be exactly `openlibrary.org` or `archive.org`, or end with `.archive.org`, compared on the parsed host. URLs with user info or a non-default port fail. Any other hop fails the download.
  - The dated filename is the last path segment of the final URL, taken before percent-decoding. It must fully match `^ol_dump_(ratings|reading-log|works|authors)_(\d{4}-\d{2}-\d{2})\.txt\.gz$`, the dataset in it must be the one requested, the date must be a real date, and the resolved path must stay inside `data/raw/`. Otherwise fail.
  - Download to a temporary name in `data/raw/`, check the size against `Content-Length`, then rename to the dated filename. Skip the download only if the dated file already exists.
  - Requests ask for the file unchanged (`Accept-Encoding: identity`); a response with any other `Content-Encoding` fails.
  - A missing or empty `Content-Length` fails. The size check counts the raw bytes received. Maximum size per file, about 10 times the size seen in December 2026: ratings 100 MB, reading log 1.5 GB (decimal units).
  - Each read times out after 30 seconds, and a whole file after 60 minutes.
  - Any failure, including a network error, deletes the temporary file. Temporary files left by a run that was killed outright are deleted at the start of the next download of that dataset. Later steps read only files matching the dated filename pattern.
  - Network and file-system errors end with `download failed: ...` and exit code 1.
  - The User-Agent names the project and its repository, with no personal details.
- Profile: `shelf-signal profile [ratings] [reading-log] [--snapshot YYYY-MM-DD] [--raw-dir DIR] [--out-dir DIR]` reads the dated dumps with DuckDB and writes `docs/profiling/<snapshot>.md`. The report holds aggregate numbers only, never rows. Values other than the expected ratings and shelves (section 3) are counted but not printed. Lines with the wrong number of columns are counted as rejected; a missing or empty dump fails.
- Convert: `shelf-signal convert [ratings] [reading-log] [--snapshot YYYY-MM-DD] [--raw-dir DIR] [--out-dir DIR]` writes Parquet to `data/parquet/<dataset>/snapshot_date=YYYY-MM-DD/data.parquet` ([ADR 0014](docs/decisions/0014-typed-parquet-and-rejects.md)):
  - Columns: `work_key`, `edition_key`, `rating` (`TINYINT`) or `shelf`, `date` (`DATE`). `\N` becomes NULL. The snapshot date is not stored in the file; it comes from the folder name.
  - A rating converts only if it is plain digits that fit `TINYINT` (up to 127), a date only if it is a real date written `YYYY-MM-DD` from year 0001 on. Lines with the wrong number of columns or a value that does not convert are skipped and counted per cause. A dump with no valid rows fails.
  - The file is written in `data/parquet/.tmp/`, then moved into place. Its row count must equal the lines read minus the rejected ones, counted separately from the write. Temporary folders left by a killed run are deleted at the start of the next conversion of that dataset; a symlinked `.tmp` fails the run. Two runs of the same dataset must not overlap.
- Each dump is a full snapshot. Re-running a snapshot replaces its partition and never appends.
- Load into DuckDB: `shelf-signal load [ratings] [reading-log] [--parquet-dir DIR] [--database FILE]` creates one view per dataset over all its snapshots in `data/shelf_signal.duckdb`: `raw.ratings` and `raw.reading_log` ([ADR 0015](docs/decisions/0015-raw-views-absolute-paths.md)). Hive partitioning gives each row its `snapshot_date` (`DATE`).
  - Every Parquet file must have exactly the columns and types that `convert` writes, and at least one row, and each view must return the same row count per snapshot as the files checked. An unexpected `snapshot_date=` folder fails, and so does a path containing `*`, `?`, `[` or `\`, which DuckDB reads as a pattern.
  - The views are replaced in one transaction, so a failed load keeps the old ones. Re-running rebuilds the views; row counts per snapshot stay the same.
  - Staging models use the latest snapshot; older ones stay available for comparisons. dbt uses the same file as its target database.
- Ingest: `shelf-signal ingest [--data-dir DIR]` runs download, convert and load for ratings and reading log, and stops at the first failure, naming the step. It converts the snapshot that Open Library currently publishes, and fails if the two datasets are published for different dates. `profile` is not part of it, because it writes a committed report.
- Keep only works and authors that appear in ratings or the reading log, plus works found by the ISBN lookup for my Goodreads export (section 5), and their authors.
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

Tests: unique and not-null keys, relationships between facts and dimensions, rating an integer from 1 to 5, accepted shelf values (section 3).
Every mart model and column has a description, because the agent reads them.

### Goodreads matching
Match on ISBN13 first, then on normalised title and author. The approach is still proposed in [ADR 0006](docs/decisions/0006-goodreads-matching.md) and is decided in milestone 2:
- The works dump has no ISBNs, so the ISBN step looks up works through the Open Library API, in Python, before the works dump is ingested. Its work keys feed the works filter in section 4.
- The title and author fallback runs in dbt (`int_goodreads_matched`) against the filtered works. A book with no ISBN match and no Open Library ratings or shelf entries stays unmatched.
- The lookup sends my ISBNs to `openlibrary.org` over HTTPS, with contact details from `.env` that are never committed. Its cache lives under `data/private/`.

Report the match rate in the README.

### Recommendations
Candidates are unread works that share an author or subject with books I rated 4 or 5. Rank them by rating count and average. Each row stores the reason it was picked. The agent explains the reason and does not invent one.

## 6. Agent
Usage: `shelf-signal ask "Which authors gained the most readers last year?"`

Steps: read mart descriptions, write SQL, check it, run it, answer, and show the SQL.

Safety rules (why: [ADR 0010](docs/decisions/0010-agent-database.md)):
- **Mart allowlist:** the dbt models under `dbt/models/marts/`. The SQL check and the agent database build both read it from there.
- **Agent database:** `data/agent.duckdb` holds only the mart tables. It is built under a temporary name. Before the rename, the build checks that the catalog holds exactly the allowlisted tables and nothing else (no views, macros, sequences or attached databases). A test checks the same on sample data.
- **Connection:** read-only, with `enable_external_access=false` and `lock_configuration=true` set in the connection config at connect time, plus `memory_limit` and `threads` limits.
- **SQL check:** exactly one `SELECT` statement. After CTE names are resolved, every table reference must be an allowlisted mart table. Table functions (such as `read_csv`, `read_parquet`, `glob`, `duckdb_*()`) and string-literal table references are rejected.
- **Limits:** the timeout is enforced with `connection.interrupt()` from a timer, because DuckDB has no statement timeout. The row limit is enforced with `fetchmany(limit + 1)`, not by rewriting the SQL.
- **Model calls:** at most 3 per question (first try and 2 repairs after a failed check), each with a fixed `max_tokens` set in `.env`, enforced in code. Eval runs follow the same cap.
- **Untrusted results:** query results come from data anyone can edit on Open Library. The model gets no tool other than the guarded SQL runner, and control characters are stripped before printing.
- If the data cannot answer the question, say so.
- Answers about readers follow the [definition in section 3](#readers).
- API key in `.env`, never committed

## 7. Evaluation
- `eval/questions.yaml` holds 20 to 30 questions with reference SQL, including some that should be refused.
- Run against the made-up fixture data only, so the expected results do not change ([ADR 0004](docs/decisions/0004-personal-data-stays-local.md)). The eval runner builds its own fixture database and refuses to run against `data/agent.duckdb`. Committed eval files and published results contain no rows from my real export.
- A question passes when the agent's result set matches the reference:
  - Row order is ignored, unless the question is marked `ordered: true`.
  - Floats are rounded to 2 decimal places before comparing.
  - Column names are not compared; column order and values are. Extra or missing columns fail.
  - Top-N questions state the tie-break in the question text (for example "top 5 by readers, ties by title"), and the reference SQL uses it.
  - A question marked `should_refuse: true` passes only if the agent refuses. Any other question fails if it refuses.
- Target: 80% or better. Publish the real score, the model used and the date.

## 8. Orchestration and CI
- Airflow DAG, in this order: download dumps; ingest the Goodreads export and run the ISBN lookup (cached); convert and filter to Parquet; load the views; `dbt build`; copy marts to `data/agent.duckdb`. Monthly, with retries.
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
docs/               decisions, milestones, journal, profiling reports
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
