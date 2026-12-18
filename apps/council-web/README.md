# Council front end

The web app people use to convene the council and read its decision records, at `https://council.<domain>`. Phase 6.1; the decision is [ADR 0018](../../adr/0018-council-front-end.md). Folders, tags and archive came in Phase 7.0 ([ADR 0021](../../adr/0021-folders.md)); picking the seats and models, the estimate and the account menu in Phase 7.1 ([ADR 0022](../../adr/0022-service-boundaries.md)); each person's look, compact or comfortable and light, dark or system, in Phase 7.2 ([ADR 0024](../../adr/0024-each-persons-look.md)).

| Page | What it shows |
| --- | --- |
| `/` | Your folders: a greeting with this month's totals, a quick brief, the latest records, the folders as a stack of real folders (the most recently used in front), and every folder |
| `/folders/<id>` | A folder (or `all`, `unfiled`, `archive`): the folder as a colored panel with its rules and numbers, its records as cards grouped by month, searchable and by tag; tick records to move, tag, archive or restore them, in place |
| `/new` | Write a brief, choose where it is filed, add tags; choose how the council works (One model, Draft and check, Focused council, Full council, each with its price and time for this brief); your saved councils (apply one, save the current one; your default council is where a new brief starts); pick who answers (each seat on or off, the model in each seat and the clerk's, from a list with each model's maker, what its provider keeps, its price and typical time); the estimate (about, at most, time, seats answering) and what is left of the month's budget; convene the council or save the brief as a draft; your saved briefs |
| `/folders/<id>/settings` | A folder's name, color, place, who sees it, which seats may read its briefs, confidential, archive (`/folders/new/settings` makes one) |
| `/run` | The council in session: the seats in an arc light up as they answer; pick one to read its answer; the clerk's summary and verdict follow; a follow-up box when it ends |
| `/records/<id>` | A decision record: how the council worked, the points scored (evidence, feasibility, cost to act) with the challenge each met, your call on each (accept, reject, edit in your words; only for the person who convened it) and the final decision written from your calls; the verdict, the steps in order, who backs which claim, the clerk's summary, every seat's answer, what each provider keeps, open questions; print or save as PDF |
| `/signed-out` | After signing out, or when sign-in was refused |

## How it is built

- **Sign-in:** Keycloak, authorization code with PKCE, as the confidential client `council-web`. Only people with the realm role `workspace-user` get in. The browser holds one signed, HTTP-only, secure session cookie (8 hours); no token or key reaches the page. Signing out also ends the Keycloak session.
- **Backend** (`web/app.py`, FastAPI): pages, sign-in, and a small API (`/api/me`, `/api/library`, `/api/runs`, `/api/runs/<id>`, `POST`/`PATCH /api/runs`, `/api/folders`, `/api/drafts`, `/api/seats`, `/api/models`, `/api/budget`, `POST /api/estimate`, `PUT /api/runs/<id>/calls/<n>`, `POST /api/runs/<id>/final`, `/api/councils`, `/api/preferences`). It holds no business rules (ADR 0022): it passes requests to the council, library and catalog services inside the cluster, each with its own key, names the signed-in person to it (`web:<username>`, from the session, never from the page), and passes the run's event stream straight to the page. Every change is accepted only from this site (the `Origin` header). A follow-up always stays in its record's folder, under its rules.
- **Pages** (`web/pages`, `web/static`): plain HTML, CSS and JavaScript, no build step and no outside scripts. The content security policy allows scripts only from this site; model text is escaped and shown as simple Markdown, never as HTML.
- **Look:** the Polyclave theme (colors, Geist fonts, logo) comes from `https://app.<domain>/theme/`, the same files as the About page; `web/static/app.css` adds the council's screens and `web/static/ui.css` the Phase 7.0 look of the folder pages (folders as real folders in their own color, big numbers in soft tiles). Folder colors are set by script as CSS variables, so the content security policy still forbids inline styles.
- **Each person's look** (Phase 7.2): density (compact, the default, or comfortable) and theme (light, the default, dark, or system), kept by the library. The server writes them on `<html>` (`data-density`, `data-theme`, and the class `is-dark` for dark) so a page never paints in the wrong look; `web/static/theme.js`, loaded in `<head>`, follows the device for system. Every color in `app.css` and `ui.css` is a variable; `web/static/look.css` sets each variable for the four looks and the compact sizes. New styles use variables, never fixed colors.
- **Getting around:** every page has a back button and a breadcrumb, and the browser's Back works. Keys: `/` search, `N` new brief, `G` go to a folder, `F` follow-up on a record, `Esc` back (or clear a selection, or close a dialog or the account menu), `←` `→` the previous or next record of the list it was opened from, `?` the shortcuts. Moving, tagging and archiving update the page in place.
- **Account menu** (the initials, every page): name, username and email, member and administrator, signed in with a passkey (when Keycloak says so), your decisions, what your runs cost this month and your folders, your density and theme (they change at once and follow you to any computer), your default council and your saved councils (make one the default, rename, delete), when the session ends, a link to your Keycloak account page (passkeys, password, sessions), the shortcuts, and sign-out.

| Path | What it is |
| --- | --- |
| `web/app.py` | The backend |
| `web/pages/`, `web/static/` | The pages, styles and scripts |
| `tests/` | Tests with a fake Keycloak and a fake council: `python -m pytest -q tests` |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/council-web:<VERSION>`, from our mirrored Python image, non-root |
| `VERSION` | Bump it to publish a new image; CI never overwrites a published version |

Deployment: `platform/charts/council-web`. Settings come from the environment: `PUBLIC_URL`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `THEME_URL`, `COUNCIL_URL`, `LIBRARY_URL`, `CATALOG_URL`, `REQUIRED_ROLE`, `SESSION_HOURS`; secrets from `council-web-env`: `OIDC_CLIENT_SECRET`, `SESSION_SECRET`, `COUNCIL_API_KEY`, `LIBRARY_API_KEY`, `CATALOG_API_KEY`.
