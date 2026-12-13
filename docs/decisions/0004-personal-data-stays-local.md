# 0004: Personal data stays local

Status: Accepted
Date: 2026-12-13

## Context
The repository is public and the Goodreads export is personal.

## Decision
The export lives in `data/private/`, which git ignores. Tests and CI use made-up data. Review text and private notes are dropped at ingest.

## Consequences
Others cannot reproduce the personal results, but can run the project with sample data. When the agent answers personal questions, parts of the reading history are sent to the model API.
