# 0005: Agent reads marts only

Status: Accepted
Date: 2026-12-13

## Context
Model-written SQL can be wrong or unsafe.

## Options
- Access to all tables: flexible, more errors
- Marts only: smaller and documented
- Fixed query templates: safe, but hardly an agent

## Decision
Read-only access to marts, with the checks listed in spec section 6.

## Consequences
Mart design and column descriptions directly affect answer quality. Some questions need a new mart.
