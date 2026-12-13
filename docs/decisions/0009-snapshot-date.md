# 0009: Snapshot date from the dated dump filename

Status: Accepted
Date: 2026-12-13

## Context
Parquet is written to `snapshot_date=YYYY-MM-DD/` partitions, and re-running a snapshot must replace its partition, not add a new one (spec section 4). The spec's URLs end in `_latest`, which do not say which date a dump is from. A check on 2026-12-13 showed that `ol_dump_ratings_latest.txt.gz` redirects to `archive.org/download/ol_dump_2026-11-30/ol_dump_ratings_2026-11-30.txt.gz`, whose `Last-Modified` header is 2026-12-03.

## Options
- Download date: simple, but running on two days creates two partitions for the same dump
- `Last-Modified` header: stable, but it is the upload date, not the dump date, and can change if the file is re-uploaded
- Date in the dated filename the redirect points to: matches Open Library's own name for the dump

## Decision
Resolve the `_latest` redirect and take the date from the dated filename. The filename is network input, so it is validated against a strict pattern before use (spec section 4). Download to a temporary name and rename to the dated filename only when complete; skip the download if the dated file already exists.

## Consequences
Re-runs within a month are idempotent and need no download. Ingestion depends on the redirect and filename pattern; if either changes, ingestion must fail loudly rather than guess a date.
