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
uv, with Python 3.12 pinned in `.python-version` and `pyproject.toml`, and `uv.lock` committed.

## Consequences
A fresh clone needs only uv: `uv sync` installs the right Python and exact dependencies. Readers must install uv first. Revisit the Python version when dbt and Airflow support a newer one.
