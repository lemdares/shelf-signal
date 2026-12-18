# Shelf Signal

A small data platform about books and reading habits, with an agent that answers questions in plain English.

**Status:** milestone 1 in progress. Downloading, profiling and converting the dumps to Parquet work; loading them into DuckDB is next.

## Setup
Requires [uv](https://docs.astral.sh/uv/). It installs the pinned Python version itself.

```bash
uv sync                    # create .venv with exact versions from uv.lock
uv run pytest              # run tests
uv run ruff check .        # lint
uv run ruff format .       # format
uv run shelf-signal --version
```

## Usage
Run commands from the repository root. Data goes to `data/`, which git ignores.

```bash
uv run shelf-signal download            # latest ratings and reading-log dumps into data/raw/
uv run shelf-signal download ratings    # one dataset; --raw-dir DIR saves elsewhere
uv run shelf-signal profile             # profile the latest dumps into docs/profiling/
uv run shelf-signal convert             # latest dumps to typed Parquet in data/parquet/
```

Re-running `download` skips files that are already there; re-running `convert` replaces that snapshot's Parquet. Rules: [spec section 4](spec.md#4-ingestion).

## Contributing workflow
Each change is a small, reviewed pull request: see [spec section 8](spec.md#8-orchestration-and-ci) and [ADR 0008](docs/decisions/0008-pull-request-review.md).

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
