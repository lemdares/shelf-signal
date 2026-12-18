# Milestones and steps

Plan assumes 3 to 6 hours per week from 14 December 2026. Dates are targets; move them when needed and note why in the journal.

## M1 Ingest (target 27 Dec 2026)
- [x] Set up repo, Python environment, ruff and pytest
- [x] Download ratings and reading log dumps
- [x] Profile them: row counts, date range, shelf values, rating scale
- [ ] Write Parquet partitioned by snapshot date
- [ ] Load into DuckDB with one command, safe to re-run
- [ ] Decide whether the dates support trend questions, and record it

## M2 Model (target 17 Jan 2027)
- [ ] Ingest the Goodreads export and look up ISBNs through the API (cached)
- [ ] Ingest works and authors, filtered to active and ISBN-matched ones
- [ ] Set up dbt project and staging models
- [ ] Match remaining books by title and author in dbt
- [ ] Record the match rate and decide ADR 0006
- [ ] Build intermediate models and marts
- [ ] Add tests and descriptions
- [ ] Add lineage graph to README

## M3 Automate (target 31 Jan 2027)
- [ ] Made-up fixture data
- [ ] GitHub Actions workflow: add `dbt build` on fixture data (lint, tests and secret scan already run since M1, [ADR 0008](decisions/0008-pull-request-review.md))
- [ ] Airflow in Docker and monthly DAG

## M4 Agent (target 21 Feb 2027)
- [ ] Write evaluation questions first
- [ ] Guarded SQL runner
- [ ] Agent CLI
- [ ] Evaluation runner and first score
- [ ] Improve and record the score again

## M5 Polish (target 7 Mar 2027)
- [ ] Architecture diagram and demo GIF
- [ ] Test the setup from a fresh clone
- [ ] Lessons learned in README
