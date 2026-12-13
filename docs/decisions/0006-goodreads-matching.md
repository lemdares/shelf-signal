# 0006: How to match Goodreads books

Status: Proposed (decide in milestone 2)
Date: 2026-12-13

## Context
The export identifies books by title, author and sometimes ISBN. The works dump is keyed by Open Library work, so a lookup from ISBN to work is needed.

## Options
- Open Library API, cached: small effort for a few hundred books, depends on the service
- Editions dump (about 9 GB): reproducible and offline, much heavier
- Title and author only: simple, more wrong matches

## Proposed decision
API lookup by ISBN with a local cache, then title and author as fallback. Send a User-Agent with contact details read from `.env`, never committed, and respect the rate limit.

## Consequences
Record the match rate. Move to the editions dump if it is too low.
