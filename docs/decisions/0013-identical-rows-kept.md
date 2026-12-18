# 0013: Identical rows are kept

Status: Accepted
Date: 2026-12-17

## Context
Ratings and reading log rows have no user ID (spec section 3), so two rows with the same work, edition, value and date cannot be told apart. They may be one person's entry exported twice, or two people who did the same thing on the same day. Profiling the 2026-11-30 snapshot ([report](../profiling/2026-11-30.md)) found 10,710 extra copies in ratings (0.99% of rows) and 855,965 in the reading log (6.34%).

## Options
- Keep every row. Counts may include some true duplicates.
- Remove identical rows. Counts may lose real entries from different people.
- Keep them, but flag them in staging so a model can choose.

## Decision
Keep every row. Nothing in the data shows that identical rows are errors, and removing them would undercount popular works, where same-day entries are most likely.

## Consequences
Rating and shelf counts may be slightly high, by at most the shares above for this snapshot. The profile report keeps counting the extra copies, so a jump in a later snapshot is visible. If Open Library adds a user ID or documents the cause, revisit this decision.
