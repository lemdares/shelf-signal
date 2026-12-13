# 0003: Monthly dumps as the main source

Status: Accepted
Date: 2026-12-13

## Context
The project needs book data in bulk. Open Library asks users not to bulk download through its APIs and offers monthly dumps instead.

## Options
- Monthly dumps: complete, large files, up to a month old
- APIs: fresh, not meant for bulk use
- Scraping: out of scope

## Decision
Use the monthly dumps.

## Consequences
The pipeline is batch and monthly. Large files must be filtered early.
