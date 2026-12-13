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
API lookup by ISBN in Python before the works dump is ingested, with a local cache under `data/private/`, then title and author as fallback in dbt. Use HTTPS to `openlibrary.org` only. Send a User-Agent with contact details read from `.env`, never committed, and respect the rate limit.

## Consequences
Record the match rate. Move to the editions dump if it is too low.
Privacy: the lookup sends the ISBNs of my books to Open Library together with my contact details, so a third party can link part of my reading list to me. The editions dump would avoid this.
