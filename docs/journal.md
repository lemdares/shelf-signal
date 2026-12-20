# Journal

Newest first. One short entry per work session.

Template:

```
## YYYY-MM-DD
- Done:
- Learned:
- Problems:
- Next:
```

## 2026-12-20
- Done: `shelf-signal load` (views `raw.ratings` and `raw.reading_log`) and `shelf-signal ingest` (download, convert, load). Owner decided: absolute paths in the views and schema `raw` ([ADR 0015](decisions/0015-raw-views-absolute-paths.md)). Real `ingest` run twice: snapshot 2026-11-30, ratings 1,080,014 rows and reading log 13,503,908 rows both times, identical output, about 7 s each with both dumps already downloaded, peak memory about 2.4 GB. This meets the milestone 1 acceptance check in spec section 10. The database file is 274 KB, because it holds views and no rows.
- Learned: a DuckDB view over a relative path only works from the folder it was written for. `create view` accepts no parameters, so the path is escaped and written into the SQL. DuckDB can roll back `create view`, so several views can be replaced together or not at all.
- Review: both reviewers, 0 blockers. Fixed: DuckDB reads a backslash in a path as a folder separator, so a view could read other files than the ones checked (security should-fix, reproduced by the reviewer); such paths are refused, and row counts through the view are compared with the checked files. Two missing tests (quality should-fix): `ingest` converts the published snapshot and not the newest on disk, and the column check covers every file. Also: file errors end as `load failed`, clearer error text when the database is locked, and the load step added to the pipeline order in spec section 8.
- Problems: none.
- Next: decide whether the dates support trend questions (M1 task 6).

## 2026-12-18
- Done: `shelf-signal convert` writes typed Parquet per snapshot; shared dump reading moved to `dumps.py`, and the profile report came out byte-for-byte identical after the move. Owner decided: types set when writing Parquet, bad lines skipped and counted, command named `convert` ([ADR 0014](decisions/0014-typed-parquet-and-rejects.md)). Real run on 2026-11-30: ratings 1,080,014 rows and reading log 13,503,908 rows in and out, 0 rejected, about 3 s; the second run gave the same counts. Counts per rating and shelf, distinct works, missing editions and date ranges read back from Parquet match the profile report.
- Learned: DuckDB's cast is lenient: `'4.6'` becomes rating 5 and `'2021-05-06T10:00'` loses its time, so the text form is checked before casting. A Parquet file inside a `snapshot_date=` folder gets that column added on read unless `hive_partitioning = false`. Parquet files (9.1 MB and 116.6 MB) are only a little smaller than the gzip dumps, because the keys are long unique strings; the gain is types and reading single columns.
- Review: both reviewers, 0 blockers. Fixed: leftover-folder cleanup followed a symlinked `.tmp` and could delete outside `data/parquet/` (security should-fix; now refused, and only this module's folder names for the datasets being converted are removed); the row count check compared the write query with itself, so it could not catch a filter dropping good rows (quality should-fix; the expected count now comes from the reject conditions); a README line read as if `convert` skips existing output; year 0000 rejected; spec wording, options and docstrings. The new count check caught a bug in the year-0000 fix right away: for an impossible date the check returned NULL instead of false, so the row was dropped but not counted. Known limit: two runs of the same dataset must not overlap.
- Problems: peak memory was about 2.6 GB, because the whole dump is loaded as text before converting.
- Next: load the Parquet into `data/shelf_signal.duckdb` with one command (M1 task 5).

## 2026-12-17
- Done: `shelf-signal profile` with DuckDB 2.0.1, report in [docs/profiling/2026-11-30.md](profiling/2026-11-30.md). Snapshot 2026-11-30: ratings 1,080,014 rows, reading log 13,503,908 rows; no rejected lines, malformed keys or invalid dates in either. Both files take about 3 seconds together. Owner decided: a reader is Already Read, Currently Reading or Stopped Reading ([ADR 0012](decisions/0012-readers-definition.md)); ratings are integers 1 to 5; identical rows are kept ([ADR 0013](decisions/0013-identical-rows-kept.md)).
- Learned: DuckDB keeps its rejects table between reads, so it must be cleared per file (a test caught the second file reporting the first file's rejects). Its format sniffer fails on an empty file; with explicit columns it can be turned off. Without user IDs, identical rows are not necessarily duplicates.
- Review: both reviewers, 0 blockers. Fixed: the report lists only the expected rating and shelf values and counts any others without printing them, DuckDB runs with extension autoloading off, spill files in `data/tmp/` and its settings locked, error messages keep only the first line of the DuckDB error, "no valid rows (N rejected)" when every line is rejected, a count of dates not written as `YYYY-MM-DD`, docstrings, more tests, and a wrong yearly range in this entry. A new test found that DuckDB writes one reject entry per missing column, so a line missing two columns counted as two rejected rows; rejected rows are now distinct lines. The real report did not change (0 rejects).
- Problems: ratings dated 2026 are 489,881 of 1,080,014 (45%), against 67,980 to 120,259 in each year from 2020 to 2025 (2018: 15,772, 2019: 40,197); the reading log shows no such jump. Cause unknown; input for the trend decision (M1 task 6).
- Next: write Parquet partitioned by snapshot date.

## 2026-12-16
- Done: `shelf-signal download` with httpx ([ADR 0011](decisions/0011-httpx.md)), following spec section 4 and the five download details deferred from the spec review. Tests all offline (final count below). Real run: both files downloaded, snapshot 2026-11-30, ratings 9,543,143 bytes and reading log 128,147,516 bytes, about 4 minutes; `gzip -t` passes on both. Second run skipped both in about 5 seconds.
- Learned: a time limit checked per chunk only works if chunks arrive; buffering hides a slow sender. httpx decodes `%2F` to `/` in `url.path`, so the filename must come from the raw path; a test caught this. httpx drops an explicit `:443`, so any port left is non-default. The redirect chain on 2026-12-16 was the same as on 2026-12-13, ending at `ia800603`/`ia600603.us.archive.org`.
- Review: both reviewers, 0 blockers. Fixed: errors that escaped as tracebacks, empty files rejected, `Accept-Encoding: identity` and fail on any encoding, 60-minute limit per file, exact 5-redirect boundary tests, decimal MB, spec 0.3 (the owner decided every behaviour change bumps the version). Checked httpx 0.29.0: real tagged release on encode/httpx, `uv.lock` hashes match PyPI. Final check found that the 60-minute limit never ran for a trickling server, because `iter_raw(1 MB)` buffers until a full chunk; fixed by reading without a chunk size, with a test that failed before the fix. 
- Fresh independent review of PR 4 (2026-12-17): 0 blockers, 0 should-fix. Fixed: openlibrary.org host exact as the spec says, leftover `.part` files from a killed run removed on the next run, file-system errors end as `download failed`, one path rule for spec section 4. Final count: 42 download tests, 45 in total, all offline.
- Problems: a re-check download hit the 30-second read timeout once; it failed cleanly with no partial file, and the retry produced a file identical to the first download.
- Next: profile the two dumps (row counts, date range, shelf values, rating scale).

## 2026-12-13 (session 5)
- Done: spec 0.2 with the six accepted proposals from the first spec review: snapshot date from the dated dump filename ([ADR 0009](decisions/0009-snapshot-date.md)), M1 DuckDB views, separate marts-only agent database ([ADR 0010](decisions/0010-agent-database.md)), works filter keeps my matched books, ISBN lookup through the API with contact details from `.env`, and an exact eval pass rule. Also: "readers" are shelf entries.
- Learned: `_latest` URLs redirect to dated files on archive.org (checked 2026-12-13: snapshot 2026-11-30, ratings 9.5 MB and reading log 128 MB compressed). `Last-Modified` is the upload date (2026-12-03), not the dump date.
- Problems: both reviewers found gaps (0 blockers, 12 should-fix, 5 nits). The owner chose: ISBN lookup in Python before works ingest, views over all snapshots, ADR 0006 stays Proposed, and all four hardening areas added now (download safety, agent SQL guard, ISBN privacy, eval rules). M2 tasks reordered to match.
- Second review round: 0 blockers. Fixed: full pipeline order in section 8, agent database checked at build time, mart allowlist from `dbt/models/marts/`, eval uses its own fixture database, tie-breaks stated in questions, at most 3 model calls per question with fixed `max_tokens`, M2 task to decide ADR 0006. Guard rules moved from ADR 0010 to spec section 6 so they can grow.
- Deferred to the code PRs: host check on parsed hostname without userinfo or ports, fail on missing `Content-Length`, raw-byte size check, maximum download size, temp file in `data/raw/` deleted on failure (M1 download); ISBN API redirects and work-key format check (M2); scope-aware CTE resolution with normalised names, temp-directory limit, extension autoload off (M4 agent).
- Next: M1 task 2, download the ratings and reading log dumps.

## 2026-12-13 (session 4)
- Done: ran both local reviewers on PR 1 (0 blockers, 4 should-fix, 4 nits across the two). Applied the owner's choices: hatchling pinned to 1.33.0, Python pinned to 3.12.16 in `.python-version`, two-week cooldown for all dependencies via `exclude-newer` (ruff 0.17.7 -> 0.17.6), plus a docstring and a version fallback.
- Learned: `uv.lock` does not lock build dependencies; `.python-version` with only `3.12` lets CI pick any patch release. Stacked PRs must be merged bottom-up, or the upper one lands in the lower branch instead of `main`.
- Problems: PR 2 merged into PR 1's branch rather than `main`; no work lost.
- Next: merge PR 1, then a docs PR applying the accepted spec proposals.

## 2026-12-13 (session 3)
- Done: pull request template with background, checks and review sections; CI with ruff, pytest and a gitleaks secret scan, no model API key; two local review subagents for quality and security ([ADR 0008](decisions/0008-pull-request-review.md)). First run of both reviewers on this change: no blockers, 2 should-fix and 6 nits, handled in the pull request.
- Learned: custom subagents in `.claude/agents/` only load when a Claude Code session starts, so the first review ran through general-purpose agents told to follow those files.
- Problems: none so far; CI has not run on GitHub yet when this was written.
- Next: merge PR 1 and this one, then decide on the spec issues from the first review.

## 2026-12-13 (session 2)
- Done: reviewed the spec and listed open issues; set up git and the public GitHub repo; Python project with uv, Python 3.12.16, ruff 0.17.7 and pytest 9.2.0 ([ADR 0007](decisions/0007-uv-and-python-3-12.md)); `shelf-signal --version` stub and two smoke tests, all passing.
- Learned: system Python is 3.14, which dbt and Airflow may not support yet, so uv installs a separate 3.12 used only by this project.
- Problems: none in the build. Spec issues found in review are not yet applied: snapshot date for `_latest` dumps, meaning of "load into DuckDB" in M1, DuckDB external access vs Parquet, works filter dropping my own books, ISBN lookup and contact details.
- Next: decide on the spec issues, then download the ratings and reading log dumps.

## 2026-12-13
- Done: chose the project, wrote intent, spec, milestones and first ADRs.
- Next: set up the repo and start milestone 1.
