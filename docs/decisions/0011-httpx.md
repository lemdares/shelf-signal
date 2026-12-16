# 0011: httpx as the HTTP client

Status: Accepted
Date: 2026-12-16

## Context
Downloading the dumps needs an HTTP client that lets the code check every redirect hop itself (spec section 4), stream large files, count the raw bytes received, and be tested without network access. It is the project's first runtime dependency.

## Options
- httpx: redirects can be turned off and followed by hand, streams raw bytes with `iter_raw()`, and ships a fake transport (`MockTransport`) for tests, so no extra test library is needed
- requests: the most widely known, but tests need a separate mocking library, and raw-byte streaming is less direct
- Standard library (`urllib`): no dependency, but turning off redirects and faking responses in tests is clumsy

## Decision
httpx, pinned to an exact version in `pyproject.toml` (0.29.0 at the time of writing; `uv.lock` holds the exact versions of it and its dependencies).

## Consequences
Downloads and their safety rules are tested fully offline in CI. httpx brings its own dependencies; `uv.lock` lists them with exact versions and hashes. httpx also supports async, which this project does not use.
