# ADR 0024: Each person's look: density and theme

**Status:** accepted · **Date:** 2026-12

## Context
The Phase 6 and 7 screens were made to show the platform well: big headlines, large cards, generous space, the brief page and the live session always dark. People who work in Polyclave all day asked for more on one screen and calmer type, and some want a dark screen all day while others want none. The screens for a compact look were approved on Dec 18, 2026 (`polyclave-design`, `phase-7-2-compact`).

## Decision
- **Two settings per person.** Density: **compact** (the default; smaller headings, 13-pixel text, dense rows, tighter panels) or **comfortable** (the earlier look; phones always use it). Theme: **light** (the default), **dark**, or **system** (follows the device, and changes when the device does).
- **The library service keeps them** in its own database (table `preferences`), private to each person, like saved councils ([ADR 0022](0022-service-boundaries.md)). The front end holds no rule about them; it passes `GET`/`PUT /v1/preferences` through for the signed-in person.
- **The server writes the look on the page.** Before a page leaves the front end, `<html>` gets `data-density`, `data-theme` and, for dark, the class `is-dark`, so the first paint is right. For system, a small script file in `<head>` (not inline: the content security policy allows only files from the site) sets `is-dark` from the device before the page paints. If the library does not answer, the page opens compact and light.
- **One design system, not two sites.** Every color in the stylesheets is a variable; `look.css` gives each variable its value in the four looks and sets the compact sizes. The pages and scripts are the same in every look. Comfortable and light is the look before Phase 7.2, except that the brief page and the live session now follow the theme instead of always being dark.
- **Changed from the account menu**, at once and without reloading; if saving fails, the page goes back.
- **The public pages** (signed out, not found) keep their own look: they have no person.

## Consequences
The default look changes for everyone on the next page load: compact and light. Anyone who prefers the earlier look picks Comfortable once, on any computer. New screens are written once, with variables, and work in all four looks. The busiest pages get compact layouts of their own: in step 2 the records list (folders down the left, records as rows, a preview pane) and the record (the points as a table); in step 3 the brief page and the live session. Compact applies only on screens wider than a phone; phones keep the comfortable layout and colors.
