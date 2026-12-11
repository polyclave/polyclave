# ADR 0002: LibreChat as the workspace

**Status:** accepted · **Date:** 2026-12

## Context
We need a multi-provider chat workspace quickly, under a license that allows rebranding and redistribution.

## Decision
Use LibreChat (MIT) for the workspace, configured rather than forked. Build council-specific screens as a separate Polyclave app.

## Consequences
Fast start and upstream upgrades stay easy. Deep UI changes live in our own app, not in a fork.
