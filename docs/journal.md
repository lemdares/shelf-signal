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
