# Instructions for Claude Code

## Read first
@intent.md
@spec.md
@docs/milestones.md

Also read the latest entry in `docs/journal.md` and the index in `docs/decisions/README.md`.

## How to work
- Work on one task from the current milestone at a time.
- Show a short plan and wait for my approval before writing code.
- Use a branch and a small pull request per task.
- Before opening a pull request, run the `quality-reviewer` and `security-reviewer` subagents in parallel on the branch. Fix each finding or explain why not, and record both in the pull request ([ADR 0008](docs/decisions/0008-pull-request-review.md)).
- Fill in every section of `.github/pull_request_template.md` with real commands and results.
- Explain new concepts briefly. I need to be able to defend this code in an interview.
- If the spec is wrong or unclear, say so and propose a change. Do not silently work around it.

## Keep the documentation alive
A task is done only when the documents match the code, in the same pull request:

| If this happens | Update |
|-----------------|--------|
| A task is finished | Tick it in `docs/milestones.md` |
| A choice is made between real alternatives | New ADR in `docs/decisions/` and its index |
| Behaviour, data model or stack changes | `spec.md` |
| Setup or usage changes | `README.md` |
| A work session ends | New entry at the top of `docs/journal.md` |

Each fact lives in one place. Link to it instead of copying it.
Never rewrite an accepted ADR. Add a new one that supersedes it.
Record only what actually happened: no invented results, scores or dates.

## Never
- Commit anything under `data/`, the Goodreads export, `.env` or API keys
- Copy rows from my personal data into code, tests, docs or commit messages
- Add paid services without asking
