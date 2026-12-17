# Council front end

The web app people use to convene the council and read its decision records, at `https://council.<domain>`. Phase 6.1; the decision is [ADR 0018](../../adr/0018-council-front-end.md). Folders, tags and archive came in Phase 7.0 ([ADR 0021](../../adr/0021-folders.md)).

| Page | What it shows |
| --- | --- |
| `/` | Records: the folder tree, tags and archive on the left; the chosen folder's records grouped by month, searchable; tick records to move, tag, archive or restore them |
| `/new` | Write a brief, pick its folder (the page shows which seats will read it), add tags; convene the council or save the brief as a draft; your saved briefs |
| `/folders/<id>/settings` | A folder's name, place, who sees it, which seats may read its briefs, confidential, archive (`/folders/new/settings` makes one) |
| `/run` | The council in session: the seats in an arc light up as they answer; pick one to read its answer; the clerk's summary and verdict follow; a follow-up box when it ends |
| `/records/<id>` | A decision record: the verdict, the steps in order, who backs which claim, the clerk's summary, every seat's answer, what each provider keeps, open questions; print or save as PDF |
| `/signed-out` | After signing out, or when sign-in was refused |

## How it is built

- **Sign-in:** Keycloak, authorization code with PKCE, as the confidential client `council-web`. Only people with the realm role `workspace-user` get in. The browser holds one signed, HTTP-only, secure session cookie (8 hours); no token or key reaches the page. Signing out also ends the Keycloak session.
- **Backend** (`web/app.py`, FastAPI): pages, sign-in, and a small API (`/api/me`, `/api/library`, `/api/runs`, `/api/runs/<id>`, `POST`/`PATCH /api/runs`, `/api/folders`, `/api/drafts`). It talks to the council service inside the cluster with the council's key, names the signed-in person to it (`web:<username>`, from the session, never from the page), and passes the run's event stream straight to the page. Every change is accepted only from this site (the `Origin` header). A follow-up always stays in its record's folder, under its rules.
- **Pages** (`web/pages`, `web/static`): plain HTML, CSS and JavaScript, no build step and no outside scripts. The content security policy allows scripts only from this site; model text is escaped and shown as simple Markdown, never as HTML.
- **Look:** the Polyclave theme (colors, Geist fonts, logo) comes from `https://app.<domain>/theme/`, the same files as the About page; `web/static/app.css` adds the council's screens.

| Path | What it is |
| --- | --- |
| `web/app.py` | The backend |
| `web/pages/`, `web/static/` | The pages, styles and scripts |
| `tests/` | Tests with a fake Keycloak and a fake council: `python -m pytest -q tests` |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/council-web:<VERSION>`, from our mirrored Python image, non-root |
| `VERSION` | Bump it to publish a new image; CI never overwrites a published version |

Deployment: `platform/charts/council-web`. Settings come from the environment: `PUBLIC_URL`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `THEME_URL`, `COUNCIL_URL`, `REQUIRED_ROLE`, `SESSION_HOURS`; secrets from `council-web-env`: `OIDC_CLIENT_SECRET`, `SESSION_SECRET`, `COUNCIL_API_KEY`.
