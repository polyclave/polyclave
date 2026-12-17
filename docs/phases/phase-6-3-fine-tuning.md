# Phase 6.3: Every address behaves well

**Release:** v0.2.8 · **Completed:** Dec 17, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 6.3 removes the last rough edges between pages. No app draws its own screen before sign-in any more: the Gateway checks for each app's session cookie and sends a page request without one straight to sign-in, so the workspace's "Welcome back" and the deployment console's login page never appear. Pages fetch their fonts together with the page, so text is drawn once in its own type, and the deployment console no longer redraws itself after loading. Any made-up address under polyclave.com (any word: `jill.polyclave.com`, `aloha.polyclave.com`) and any unknown page of the platform shows the Polyclave "not found" page. The turning seats on the signed-out and not-found pages sit 96 pixels from the text. The walk-through by Raj Mars Marni that opened this phase is the exit test.

## The front door

```mermaid
flowchart LR
  v["A page request<br/>chat. or deploy."] --> c{"The app's session<br/>cookie present?"}
  c -->|"yes"| app["The app"]
  c -->|"no"| si["Straight to sign-in<br/>(/oauth/openid, /auth/login)"]
  si --> kc["Polyclave sign-in page"] -->|"session set"| app
  f["Files, API, sign-in<br/>and error paths"] --> app
```

## Any address

```mermaid
flowchart LR
  n["any-word.polyclave.com"] --> dns["DNS *.polyclave.com<br/>(names with their own record keep it)"]
  dns --> gw["Gateway: route any-address<br/>(exact routes win)"]
  gw --> nf["Polyclave not-found page<br/>404, noindex, rate limited"]
  nf --> about["About page"]
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Workspace route | chart `workspace` 0.2.0 | `/` and `/c/*` reach LibreChat only with its `refreshToken` cookie; without it, straight to `/oauth/openid` |
| Deployment console front door | chart `gateway` 0.3.0 | `/`, `/applications`, `/settings`, `/user-info` reach the console only with its `argocd.token` cookie; without it, and `/login` always, straight to `/auth/login` |
| Deployment console look | `argocd.css` v5 | No banner; Polyclave type on its login page only, so the working pages are never redrawn |
| Any address | chart `hello` 0.5.1 | Route `any-address` (`*.polyclave.com`) with a rate limit; nginx answers every other name with the not-found page (404, `noindex`, `no-store`); `www` goes to `polyclave.com` when it reaches the platform; readiness on `/healthz` |
| Wildcard DNS | external-dns | `*.polyclave.com`, ownership record `extdns-wildcard` |
| Drawn once | identity 0.6.0 (theme `6-3-0`), hello, council-web | Fonts preloaded with the page, `font-display: fallback` |
| Council front end | 0.1.2 | Unknown pages show the Polyclave not-found page; its API keeps JSON errors |
| Signed-out and not-found pages | hello | The turning seats 96 pixels from the text |
| Scripts | `88` | The exit test |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| A session-cookie check at the Gateway | The app never loads before sign-in, so nothing can flash; the cookie is only a routing hint, each app still checks its session | [ADR 0020](../../adr/0020-every-address-behaves.md) |
| One wildcard DNS record and a catch-all route | Every made-up name gets the same page; exact names keep their own records and routes | [ADR 0020](../../adr/0020-every-address-behaves.md) |
| No cookie for the whole domain | A made-up address can never receive a session; checked by the exit test | [ADR 0020](../../adr/0020-every-address-behaves.md) |
| polyclave.com stays out of scope | The website runs on its own server, outside this platform | |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| Signed-in requests to the workspace and the console were sent to sign-in again | Envoy matches a header pattern against the whole Cookie header; the first pattern described only its start | Patterns that cover the cookies before and after: `(.*[;,] ?)?refreshToken=.*` |
| The exit test saw 404 from the console with a session | The console returns its page only when asked for one (`Accept: text/html`), as browsers do | The test asks as a browser does |
| A slight flicker on the deployment console | Its banner arrived after the first frame and pushed the page down, and our stylesheet switched its type after the first frame | No banner; our type on its login page only |
| A wrong path on `polyclave.com` shows nginx's default page | The website runs on a separate server | Out of scope for the platform |

## Evidence

Deployed from branch `feat/phase-6-3-fine-tuning`:

```text
==> Components
    ok    gateway: Synced/Healthy
    ok    hello: Synced/Healthy
    ok    identity: Synced/Healthy
    ok    workspace: Synced/Healthy
    ok    council-web: Synced/Healthy
    ok    external-dns: Synced/Healthy

==> Front door: chat.polyclave.com
    ok    / without a session goes straight to sign-in
    ok    / with a session goes to the workspace
    ok    /c/new without a session goes straight to sign-in
    ok    /c/new with a session goes to the workspace
    ok    the workspace's sign-in starts at the Polyclave sign-in page
    ok    its files and API are never redirected (/api/config 200)

==> Front door: deploy.polyclave.com
    ok    / without a session goes straight to sign-in
    ok    /applications without a session goes straight to sign-in
    ok    /settings without a session goes straight to sign-in
    ok    /login without a session goes straight to sign-in
    ok    with a session the console's pages load

==> Drawn once
    ok    the sign-in page fetches its fonts with the page
    ok    the sign-in page uses theme version 6-3-0
    ok    the About page fetches its fonts with the page

==> Made-up addresses
    ok    https://nothing-here-27717.polyclave.com shows the Polyclave not-found page (404)
    ok    the not-found page never repeats what was typed
    ok    made-up addresses are not indexed
    ok    app.polyclave.com still shows the About page
    ok    unknown pages on app.polyclave.com: 404
    ok    www.polyclave.com is served elsewhere (143.244.188.45); its own host keeps its redirect

==> Unknown pages of the council
    ok    the council shows the Polyclave not-found page

==> No cookie for the whole domain
    ok    every cookie stays on its own address

Automatic checks passed. Last check, by you: the walk-through.
  1. Sign out at https://kube.polyclave.com/logout. Open https://chat.polyclave.com, https://deploy.polyclave.com, https://kube.polyclave.com and
     https://council.polyclave.com one after another: no app's own screen appears before the sign-in page.
  2. Sign in once; open each again: no flicker, no second sign-in.
  3. Open https://jack.polyclave.com and https://app.polyclave.com/jack: the Polyclave not-found page.
  4. https://app.polyclave.com/signed-out: the turning seats 96 pixels from the text.
When that works: Phase 6.3 exit test: PASS
```

The walk-through: signed out, each address went straight to the sign-in page with no app screen first; signed in once, each opened with no flicker and no second sign-in; made-up addresses showed the not-found page. Tests 87 and 70 passed again.

## Cost

One more DNS record; no new DigitalOcean resources.

## Next

Phase 7: the Tensor pack, with a council of zero-retention seats only.
