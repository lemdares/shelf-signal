# 0008: How pull requests are checked and reviewed

Status: Accepted
Date: 2026-12-13

## Context
Every task lands as a small pull request. Reviews should be repeatable and cover code quality and security, including project rules a generic reviewer does not know: personal data stays local (ADR 0004), the agent's SQL safety rules (ADR 0005, spec section 6), and documents matching the code (`CLAUDE.md`). Spec section 8 says CI does not call the model API, and [intent.md](../../intent.md) says the only expected cost is model API usage with a monthly limit.

## Options
- Plain CI checks only (lint, tests, secret scan): free and deterministic, but no review of logic or project rules
- AI review in GitHub Actions: runs on every pull request, but needs a model API key as a secret in a public repository, costs money on every push, and reads pull request text that anyone could write
- AI review run locally before opening the pull request, plus plain CI checks: no key in CI, cost stays in the owner's Claude Code usage
- Built-in Claude Code reviewers (`/code-review`, `/security-review`) only: good general coverage, no knowledge of project rules

## Decision
Plain CI checks plus local AI review.
- CI (`.github/workflows/ci.yml`) runs on every pull request: `uv sync --locked`, ruff lint and format check, pytest, and a gitleaks secret scan. No model API key.
- Before opening a pull request, two custom subagents in `.claude/agents/` review the change independently and in parallel: `quality-reviewer` and `security-reviewer`. They encode the project rules. The built-in reviewers stay available for large changes.
- Findings and how each was handled are recorded in the pull request, using `.github/pull_request_template.md`.

## Consequences
CI stays free and cannot leak a model key. The AI review depends on the owner running it, so it is a working rule in `CLAUDE.md`, not an enforced gate. The reviewer prompts must be kept up to date when the spec changes. Revisit if outside contributors start opening pull requests, or if an enforced AI gate becomes worth its cost.
