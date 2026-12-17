# Phase 6.2: One sign-in and one look

**Release:** v0.2.7 · **Completed:** Dec 17, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 6.2 makes every public address greet people the same way. There is one Polyclave sign-in page: its dark panel says where the sign-in continues to (the council, the workspace, the deployment console or the cluster console) and its card offers **Sign in with a passkey** first. No app shows a login page of its own any more: the workspace goes straight to sign-in, the deployment console's login page is skipped at the Gateway, and the cluster console is signed in at the Gateway before any of its pages load. Signing out of any app ends the session everywhere and lands on one "signed out" page. The deployment console moved to `deploy.polyclave.com`, and the About page describes each address by what it does, without naming the products behind it. Day-to-day use is in the [administrator handbook](../admin/README.md#sign-in-with-a-passkey-alone).

## How a visitor reaches an app

```mermaid
flowchart LR
  v["A visitor"] -->|"chat."| ws["Workspace<br/>straight to sign-in"]
  v -->|"council."| cw["Council front end<br/>its own redirect"]
  v -->|"deploy. (argocd. redirects)"| dl["Gateway: /login skipped<br/>to /auth/login"]
  v -->|"kube."| fd["Gateway sign-in<br/>(client cluster-console)"]
  ws --> kc["One Polyclave sign-in page<br/>auth.polyclave.com<br/>passkey first, 'continuing to'"]
  cw --> kc
  dl --> kc
  fd --> kc
  kc -->|"back with a session"| apps["The app"]
  apps -->|"sign out"| so["app.polyclave.com/signed-out"]
```

```mermaid
flowchart TB
  start["Sign-in page"] --> pk{"Passkey?"}
  pk -->|"yes, verified on the device"| done["Signed in"]
  pk -->|"no: password"| role{"Platform admin?"}
  role -->|"yes"| key["Passkey or security key<br/>as the second step"] --> done
  role -->|"no"| otp["Authenticator code,<br/>if set up"] --> done
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Sign-in theme | Keycloak 26.8.2 `keycloak.v2` with our panel | The Polyclave panel and "continuing to" card (`template.ftl`), passkey-first layout (CSS), the "waiting for your passkey" state (script), our wording and each app's address (messages); file names carry a version so browsers fetch changes |
| Passkeys | realm config | Passkeys enabled for signing in, user verification required; "Condition - credential" skips the second step after a passkey |
| Workspace | `OPENID_AUTO_REDIRECT` | No LibreChat login page; signs out to the shared page |
| Deployment console | `deploy.<domain>` | New address, sign-in named Polyclave, `/login` skipped at the Gateway, sign-out to the shared page; `argocd.<domain>` redirects |
| Cluster console front door | chart `cluster-console` 0.1.1 | Envoy Gateway OIDC (client `cluster-console`), the ID token handed to the console (audience `kubernetes`), auto-login so its own chooser never shows, a small plugin for the Polyclave logo, colors and type |
| Council front end | 0.1.1 | Signs out to the shared page |
| Public pages | chart `hello` 0.4.2 | About page without product names, the "signed out" page, turning seats on the About, signed-out and not-found pages, theme files for the other pages |
| Scripts | `87` | The exit test; `70` follows the new address |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| Replace only the panel of Keycloak's template | Every sign-in screen keeps working; an upgrade means copying one file and putting one block back | [ADR 0019](../../adr/0019-one-sign-in-one-look.md) |
| Passkey alone is enough; a password still needs a second step | A passkey verifies the person on the device and cannot be phished | [ADR 0019](../../adr/0019-one-sign-in-one-look.md) |
| Sign-in at the Gateway for the cluster console | Nothing of the console is visible signed out; the console never shows its chooser | [ADR 0019](../../adr/0019-one-sign-in-one-look.md) |
| `deploy.<domain>` and no product names on public pages | The repository documents the products; the pages describe what each address does | [ADR 0019](../../adr/0019-one-sign-in-one-look.md) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| `git add` picked up a second copy of the repository | An old clone sat inside the working copy | Unstaged and moved out of the repository |
| The sign-in page showed two logos and no layout | Browsers keep Keycloak's theme files for 30 days under the same name, so they kept the old stylesheet | Theme files carry a version in their names (`themeVersion`); the "continuing to" card shows an arrow, not a second logo |
| The cluster console still showed its "Authentication" chooser | With its own Keycloak sign-in configured, the console always shows the chooser unless auto-login is on | `config.oidc.autoLogin: true`: the console checks the sign-in the Gateway handed it and goes straight in |
| "Polyclave" hard to read next to the console's logo | The name was a fixed light color, invisible on the white sign-in screens | The name takes the color of where it sits |
| Warnings in the console's event list | Restarts during the deploys (Keycloak's startup check, new pods' readiness checks) | None needed: events are history and expire after about an hour; every pod was Running |

## Evidence

Deployed from branch `feat/phase-6-2-public-pages`:

```text
==> Components
    ok    identity: Synced/Healthy
    ok    hello: Synced/Healthy
    ok    gateway: Synced/Healthy
    ok    argocd: Synced/Healthy
    ok    headlamp: Synced/Healthy
    ok    cluster-console: Synced/Healthy
    ok    librechat: Synced/Healthy
    ok    council-web: Synced/Healthy

==> app.polyclave.com
    ok    About page served
    ok    the About page names no product (they are listed on GitHub)
    ok    the About page lists deploy.polyclave.com
    ok    shared signed-out page at https://app.polyclave.com/signed-out
    ok    the signed-out page is never cached
    ok    theme file logo.svg, readable by every address
    ok    theme file passkey.svg, readable by every address
    ok    theme file seat-ring.svg, readable by every address
    ok    theme file constellation.svg, readable by every address
    ok    theme file fonts.css, readable by every address
    ok    theme file polyclave.css, readable by every address

==> auth.polyclave.com
    ok    sign-in page has the Polyclave panel
    ok    sign-in page offers a passkey first
    ok    the passkey waiting state is loaded
    ok    signing in to council.polyclave.com says so (council-web)
    ok    signing in to chat.polyclave.com says so (librechat)
    ok    signing in to deploy.polyclave.com says so (argocd)
    ok    signing in to kube.polyclave.com says so (cluster-console)
    ok    passkeys enabled for signing in
    ok    a passkey must verify the person (face, fingerprint or PIN)
    ok    signing in with a passkey skips the second factor; a password still needs one
    ok    platform admins signing in with a password must still use a passkey or security key

==> chat.polyclave.com
    ok    the workspace sends people straight to sign-in
    ok    signing out of the workspace lands on https://app.polyclave.com/signed-out

==> deploy.polyclave.com
    ok    the console's own login page is skipped (/login goes to sign-in)
    ok    deploy.polyclave.com signs in through the Polyclave sign-in page
    ok    the old address argocd.polyclave.com redirects to deploy.polyclave.com
    ok    sign-in named Polyclave
    ok    signing out of the console lands on https://app.polyclave.com/signed-out
    ok    anonymous requests refused (401)

==> kube.polyclave.com
    ok    sign-in at the front door before any console page
    ok    /c/polyclave/settings needs sign-in (302)
    ok    /settings needs sign-in (302)
    ok    /plugins needs sign-in (302)
    ok    front-door policy accepted by the Gateway
    ok    front-door client secret decrypted in the cluster
    ok    the console never shows its own sign-in chooser
    ok    the console has the Polyclave look (plugin mounted)

==> council.polyclave.com
    ok    signing out of the council lands on https://app.polyclave.com/signed-out

Automatic checks passed. Last checks, by you (sign out of everything first: https://app.polyclave.com/signed-out explains):
  1. Open https://chat.polyclave.com: you land on the Polyclave sign-in page, "continuing to Research workspace".
  2. Sign in. Open https://council.polyclave.com, https://deploy.polyclave.com and https://kube.polyclave.com: no sign-in again,
     no login page of their own; the cluster console shows nodes and namespaces in Polyclave colors.
  3. Add a passkey on https://auth.polyclave.com/realms/polyclave/account (Account security, Passkey), sign out
     at https://kube.polyclave.com/logout, and sign in with "Sign in with a passkey" alone.
When that works: Phase 6.2 exit test: PASS
```

The Phase 3 exit test (`70-verify-identity.sh`) passed again at the new address.

## Cost

No new DigitalOcean resources. The cluster console's front door and the new pages run on the existing Gateway and nodes.

## Next

Phase 6.3: no flicker between pages (a sign-in check at the front door, so no app draws its own screen before sign-in), the sign-in page drawn in one step, a "not found" page for any unknown address under polyclave.com, and the turning seats a set distance from the text. It starts with a walk through every page and screenshots of anything that looks wrong.
