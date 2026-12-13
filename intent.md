# Intent: Shelf Signal

Status: v1.0, agreed 2026-12-13

`intent.md` says why this project exists. [spec.md](spec.md) says what to build. [docs/milestones.md](docs/milestones.md) says when.

## Why I'm building this
- Show in one public repo that I can do data engineering, analytics engineering and AI agent work.
- Have a project I can explain in a job interview, including the trade-offs.
- Learn to work with Claude Code on a real codebase.
- Keep the reasoning visible: decisions, steps and progress are documented as the project grows.

## What it is
A small data platform about books and reading habits, with an agent that answers questions about the data in plain English.

Example questions it should answer:
- Which books are often marked "want to read" but get few ratings?
- Which authors have gained the most readers in the last 12 months?
- Given my own reading history, what should I read next, and why?

## Data
- Open Library monthly dumps: ratings, reading log, works, authors
- My Goodreads library export (CSV), kept private

## Success looks like
- A stranger can understand the project from the README in two minutes.
- One command rebuilds the data from the raw dumps.
- The agent has a published evaluation score.
- I can explain every decision in `docs/decisions/`.

## Constraints
- 3 to 6 hours per week, about 12 weeks
- Runs on my own computer, with no paid cloud infrastructure
- The only expected cost is model API usage, with a monthly limit

## Out of scope for version 1
- Web scraping
- User accounts or a hosted web app
- Training my own recommendation model
