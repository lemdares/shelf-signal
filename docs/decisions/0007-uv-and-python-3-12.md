# 0007: uv and Python 3.12

Status: Accepted
Date: 2026-12-13

## Context
The spec asks for exact, pinned versions. The system Python is 3.14, and dbt Core and Airflow usually support new Python releases months after they come out.

## Options
- uv with a pinned Python: one tool installs Python, resolves and locks dependencies, fast
- venv and pip: built in, but no lockfile without extra tools, and tied to the system Python
- Poetry: lockfile, but slower and does not install Python itself

## Decision
uv, with `uv.lock` committed.
- Python: exact version (3.12.16) in `.python-version`, so local and CI use the same interpreter. `pyproject.toml` allows any 3.12.
- Build backend: pinned in `pyproject.toml` (`hatchling==1.33.0`), because `uv.lock` does not cover build dependencies. hatchling's own dependencies are not pinned; they are bounded only by the `exclude-newer` cutoff.
- Two-week cooldown: new releases are the usual window for supply-chain attacks, so `exclude-newer` in `[tool.uv]` makes `uv lock` ignore anything uploaded after a fixed cutoff date. The same rule applies to the uv version and GitHub Actions pinned in CI.

## Consequences
A fresh clone needs only uv: `uv sync` installs the right Python and exact dependencies. Readers must install uv first. Updating dependencies means moving the `exclude-newer` date forward on purpose. Revisit the Python version when dbt and Airflow support a newer one.
