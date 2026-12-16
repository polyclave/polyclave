# ADR 0017: The council service

**Status:** accepted · **Date:** 2026-12

## Context
The point of Polyclave is a council: one brief answered by several models, each in its own role, then brought together. LibreChat can show models side by side, but it cannot send one brief to seven seats with different roles, have a clerk sum up, and keep the whole run as a record.

## Decision
- **Our own small service** (`apps/council`, Python, FastAPI), deployed by `platform/charts/council` in namespace `council`. To LibreChat it is one OpenAI-compatible model, `council`, on the endpoint **Council**, which is where new chats open.
- **One round:** every seat answers at once, each from its role (Architecture, Regulatory, Economics, Market, Red team, Operations, Evidence); answers stream to the workspace as they arrive; then the clerk writes the summary (agreement, disagreement, recommendation, open questions). A failed seat is shown and the run goes on.
- **Roles are configuration,** in `platform/charts/council/files/council.yaml`, changed by pull request.
- **Decision records** in the platform's PostgreSQL (database `council`, private network): the brief, each seat's answer, model, tokens, cost and time, and the summary. Logs carry ids, counts, costs and timings only.
- **Its own keys:** the workspace must present the council's key; the council reaches models only through the gateway with its own key and monthly limit. No public address.
- **Built and published by CI** from `apps/council` to `ghcr.io/polyclave/council:<VERSION>`, on our mirrored Python image, every package pinned with its hash. A published version is never overwritten.
- **Spend is bounded:** tokens per seat and for the clerk, a time limit per model, the longest brief, and at most two runs at once.

## Consequences
A run costs roughly seven seat answers plus a summary (a few cents to tens of cents). More rounds (cross-examination, scoring against a rubric) and other councils (a confidential one of `zero-retention` seats, ADR 0016) build on the same service. The service is ours to maintain: tests run in CI, and the exit test (`84-verify-council.sh`) runs a real council.
