# Phase 7.2: The compact workbench

**Release:** v0.2.11 · **Completed:** Dec 18, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 7.2 gives people who work in Polyclave all day a calmer, denser screen. Each person now has two settings in the account menu: a **density**, compact (the new default) or comfortable (the earlier look), and a **theme**, light (the default), dark, or system to follow the device. The library service keeps both, so they follow the person to any computer, and the server writes them on every page before it leaves, so a page never paints in the wrong look ([ADR 0024](../../adr/0024-each-persons-look.md)). In the compact look the busiest pages get layouts of their own, built from the mockups approved on Dec 18, 2026: the records list with the folders down the left and a preview pane, the record with its points as a table, the brief page with the council drawn in the middle, and the live session with a panel per seat and an events log. Phones always get the comfortable layout.

## How a person's look reaches the page

```mermaid
flowchart LR
  menu["Account menu<br/>density, theme"] -->|"PUT /api/preferences"| web["council-web"]
  web -->|"PUT /v1/preferences"| lib["library<br/>table preferences"]
  page["Any signed-in page"] -->|"GET"| web
  web -->|"GET /v1/preferences"| lib
  web -->|"html data-density, data-theme,<br/>class is-dark"| browser["Browser<br/>look.css picks the colors and sizes;<br/>theme.js follows the device for system"]
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Library service | 0.4.0 (chart `library` 0.4.0) | Each person's density and theme (table `preferences`), read and changed only for that person; compact and light until they choose |
| Council service | 0.8.0 (chart `council` 0.8.0) | Each record's summary says its scenario, how many points it has and how far the person's calls have got (counts only, no text), for the compact records list |
| Council front end | 0.8.0 (chart `council-web` 0.8.0) | The look on every page from the server; density and theme in the account menu; every color a variable, set for the four looks in `look.css`; the compact records list, record, brief page and live session; compact only on screens wider than a phone |
| About page | chart `hello` 0.5.4 | Release v0.2.11 |
| Exit test | `93-verify-look.sh` (new) | The look kept and refused as it should be, private to each person, on every page; the summaries' counts; the compact parts of the four pages |

## The compact screens

| Page | Compact layout |
| --- | --- |
| Records list (a folder) | The folders down the left with this month's spending; the records as rows (scenario, your calls as a small bar, agreement, cost, time, when); the picked record in a preview pane with a small drawing of its council; `J` and `K` move, `Enter` opens |
| Record | How the run went as a thin line; the points as a table, scores in small boxes, Accept, Reject and Edit side by side; estimated against actual cost and time as two bars |
| New brief | The brief on the left; the scenarios above the council drawn in the middle (the clerk at the center, wired to each seat; seats that sit out are greyed; click one to pick its model); the estimate on the right |
| Live session | Each seat as a panel with a few lines of its answer, its cost and time; answers, cross-examination, summary and your call as a thin line; an events log; cost and time against the estimate |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| Two settings per person, density and theme; compact and light by default | Day-to-day work wants more on one screen; some people want a dark screen all day, others none | [ADR 0024](../../adr/0024-each-persons-look.md) |
| The library keeps the look; the front end only passes it through | Business data in its service with its own database, as for saved councils | [ADR 0024](../../adr/0024-each-persons-look.md) |
| The server writes the look on the page; a script file follows the device for system | The first paint is right, and the content security policy still allows no inline script | [ADR 0024](../../adr/0024-each-persons-look.md) |
| One design system: every color a variable, four sets of values | New screens are written once and work in every look | [ADR 0024](../../adr/0024-each-persons-look.md) |
| Compact only on screens wider than a phone | The dense layouts need the width; phones keep the earlier layout | [ADR 0024](../../adr/0024-each-persons-look.md) |

## Evidence

Deployed from branch `feat/phase-7-2-compact` in three steps (the look and the settings; the records list and the record; the brief page and the live session), each step with its runbook and logs in the private operations repository. The approved mockups are in the private design repository, under Phase 7.2.

The look and the compact pages (`93-verify-look.sh`):

```text
==> Components
    ok    library: Synced/Healthy
    ok    council: Synced/Healthy
    ok    council-web: Synced/Healthy
    ok    library service image 0.4.0
    ok    council service image 0.8.0
    ok    front end image 0.8.0
==> From the internet
    ok    the look's API refuses a visitor without a session (401)
    ok    changing the look is refused without a session (401)
    ok    /static/look.css is served
    ok    /static/theme.js is served
    ok    no inline scripts allowed: the theme script is a file
==> The look, kept by the library and served on every page
    asking the library and the front end ... 00:02
    ok    a page opens compact and light by default
    ok    every page loads the look stylesheet and the theme script
    ok    the library keeps a person's density and theme
    ok    changing one setting keeps the other
    ok    home, new brief, live session and records pages open in that look (dark: class is-dark)
    ok    unknown densities, themes and settings are refused
    ok    one person's change leaves another person's look as it was
    ok    the council's summaries carry the scenario, the points and the calls made (counts only)
    ok    the records list has its folder rail and preview pane; the record its estimate bars
    ok    the brief page has the council device; the live session its progress line, events and estimate bars
    ok    the test identity is back to compact and light
  Then, in a browser (only a person can do this):
    1. https://council.polyclave.com : click your initials; Density and Theme are in the menu.
    2. Pick Dark, then Comfortable: the page changes at once. Reload: it stays.
    3. Open the site in another browser: the same look. Pick Match system and switch the device's theme.
    4. Compact: a folder shows the folders on the left, the records as rows and a preview; J and K move, Enter opens.
    5. Compact: a new brief shows the council in the middle; a live session shows each seat as a panel, with an events log.
Look exit test: PASS
```

The council front end (`86-verify-council-web.sh`):

```text
==> Front end
    ok    Argo CD application council-web: Synced/Healthy
    ok    council-web running
    ok    image ghcr.io/polyclave/council-web:0.8.0, built from apps/council-web
    ok    https://council.polyclave.com answers with a valid certificate
==> Sign-in
    ok    pages send a signed-out visitor to sign in
    ok    sign-in goes to Keycloak (client council-web, with PKCE)
    ok    the sign-in cookie is HttpOnly and Secure
    ok    /api/me refused without a session (401)
    ok    /api/runs refused without a session (401)
    ok    convening refused without a session (401)
    ok    the council service's API is not reachable here (404)
==> Browser security
    ok    content security policy: own scripts only, no framing
    ok    HTTPS enforced (HSTS)
    ok    no content sniffing
    ok    the shared Polyclave theme is served (app.polyclave.com/theme)
==> A council run from the front end
    ok    29 council run(s) convened from the front end
    ok    26 with a verdict, stances and steps in the record
    ok    29 complete (every seat answered and the clerk summed up)
Phase 6.1 council front end exit test: PASS
```

The walk-throughs: density and theme changed in the account menu and kept on reload and in another browser; match system following the device; every page in the four looks; the compact records list with `J`, `K` and `Enter`; a record's calls in the points table; a new brief with the council drawing in each scenario; a live session with its seat panels and events; the comfortable layout on a phone.

## Problems met and fixed on this branch

| Problem | Fix |
| --- | --- |
| Step 1 applied the compact look on phones too | From step 2, compact applies only on screens wider than a phone, for the layouts and the colors |
| A scenario card's title row picked up the page header's style, a dark band in dark mode | The card's title row no longer takes the header's style |

## Cost

One small table in the library's database; no new service, secret or key. The exit tests call no model.

## Next

Phase 7.3: the public website on the platform ([write-up](phase-7-3-website.md)); then 7.4, the Tensor pack.
