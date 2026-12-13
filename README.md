# Shelf Signal

A small data platform about books and reading habits, with an agent that answers questions in plain English.

**Status:** milestone 1 in progress. The Python project is set up; ingestion is not built yet.

## Setup
Requires [uv](https://docs.astral.sh/uv/). It installs the pinned Python version itself.

```bash
uv sync                    # create .venv with exact versions from uv.lock
uv run pytest              # run tests
uv run ruff check .        # lint
uv run ruff format .       # format
uv run shelf-signal --version
```

## Contributing workflow
Each change is a small pull request. CI runs lint, tests and a secret scan, and two local AI reviewers check quality and security before the pull request is opened. See [ADR 0008](docs/decisions/0008-pull-request-review.md).

## Documentation
| Document | Answers |
|----------|---------|
| [intent.md](intent.md) | Why does this exist? |
| [spec.md](spec.md) | What is being built? |
| [docs/milestones.md](docs/milestones.md) | What is done and what is next? |
| [docs/decisions/](docs/decisions/README.md) | Why was it built this way? |
| [docs/journal.md](docs/journal.md) | What happened, session by session? |

## Data
Book data comes from [Open Library's monthly dumps](https://openlibrary.org/developers/dumps). Personal reading history stays local and is not part of this repository.

## Built with
Developed with Claude Code. The working rules are in [CLAUDE.md](CLAUDE.md).
