# 0012: Which shelves count as readers

Status: Accepted
Date: 2026-12-17

## Context
The dumps have no user ID, so a "reader" can only be a shelf entry (spec section 3). Questions such as "which authors gained the most readers" need a fixed rule for which shelves count. Profiling the 2026-11-30 reading log ([report](../profiling/2026-11-30.md)) found four shelves: Want to Read 82.33%, Already Read 12.78%, Currently Reading 4.85%, Stopped Reading 0.03%.

## Options
- Started reading: Already Read, Currently Reading and Stopped Reading. Someone began the book.
- Read or reading only: Already Read and Currently Reading. Abandoned reads are left out.
- All four shelves: any shelf entry, including Want to Read. Measures attention more than reading, and 82% of it is Want to Read.

## Decision
A reader is a shelf entry on Already Read, Currently Reading or Stopped Reading. Want to Read is counted separately as interest, which the first example question in intent.md needs anyway.

## Consequences
Reader counts are much smaller than shelf counts (17.7% of rows in this snapshot) and closer to actual reading. Stopped Reading is too rare to change results much. If Open Library adds a shelf, the accepted-values test in dbt fails and this rule must be revisited.
