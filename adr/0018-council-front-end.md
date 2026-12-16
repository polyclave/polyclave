# ADR 0018: The council front end

**Status:** accepted · **Date:** 2026-12

## Context
The council works in LibreChat, but LibreChat shows it as one long chat answer: no seats, no verdict, no record to come back to. People should convene the council, watch the seats answer and keep the decision record in a place made for that. Of three design directions (chamber, deliberation board, decision record), the chamber was chosen for a live session and the record, with the agreement map, for what is kept.

## Decision
- **Our own web app,** `apps/council-web`, at `council.<domain>`: a records page with the brief form, a live session (the seats in an arc light up as they answer; pick one to read it; the clerk's summary and verdict follow), and the decision record (verdict, steps, who backs which claim, every answer, where the brief went, open questions; print or save as PDF). LibreChat stays at `chat.<domain>` for single-model chat.
- **A small backend for the browser:** Keycloak sign-in with PKCE as the confidential client `council-web`; only the realm role `workspace-user` gets in; the browser holds one signed, HTTP-only, secure session cookie and never a token or key. The backend calls the council service inside the cluster with the council's key and passes the run's events straight through.
- **The council service gains a stream of events** (`POST /v1/runs`: start, each seat, the clerk, the record's data, done) and **structured records**: the clerk turns each run into a verdict, stances, claims, steps and open questions, stored with the run. LibreChat's endpoint is unchanged.
- **Plain HTML, CSS and JavaScript,** no build step and no outside scripts; a strict content security policy; model text is escaped and shown as simple Markdown.
- **One look:** the Polyclave theme (colors, fonts, logo) is loaded from `app.<domain>/theme/`, the same files as the About page, so Phase 6.2 can unify every public page from one place.

## Consequences
A run gets one more short call (the record's data), a few tenths of a cent. Every signed-in member sees every record; per-person or per-team records come when there is more than one team. Phase 6.2 brings all public pages into this design; Phase 6.3 removes flicker between them.
