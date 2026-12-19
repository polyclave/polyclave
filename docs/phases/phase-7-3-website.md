# Phase 7.3: The public website on the platform

**Release:** v0.2.12 · **Completed:** Dec 18, 2026 · **Status:** live · **Author:** Raj Mars Marni

Phase 7.3 moves the public website at polyclave.com off a shared web server and onto the platform, so it is deployed, checked and changed like everything else ([ADR 0025](../../adr/0025-public-website-on-the-platform.md)). The site runs in its own namespace and pods; its pages live in a private repository, and Argo CD deploys every change to that repository's main branch on its own. Any address that is not a page gets the site's own "not found" page. The phase also settles how people sign out: the cluster console's Log out now signs out, an ended sign-in leads back to the sign-in page instead of an "Unreachable" message, and signing out of any app signs out of all of them at once.

## How the website reaches visitors

```mermaid
flowchart LR
  repo["Private repository<br/>polyclave-website<br/>(pages, chart)"] -->|"read-only deploy key"| argo["Argo CD<br/>application website"]
  argo --> pods["namespace website<br/>nginx, two pods<br/>pages in ConfigMaps"]
  visitor["Visitor"] -->|"polyclave.com"| gw["Gateway<br/>listener https-apex<br/>certificate apex-tls"]
  gw --> pods
  www["www.polyclave.com,<br/>http://"] -->|"301"| gw
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Website | private repository `polyclave/polyclave-website` | The pages, a "not found" page in the site's look that never repeats the address asked for, nginx with security headers on every answer, clean addresses, and a check run on every push |
| Gateway | chart `gateway` 0.4.0 | Listeners and a certificate for the bare domain; only the namespace `website` may attach a route there; plain HTTP goes to HTTPS |
| Argo CD application `website` | `platform/apps/templates/website.yaml` | Reads the private repository over SSH with a read-only deploy key; deploys every change to main |
| Scripts | `67-website-repo-key.sh`, `68-website-dns.sh`, `94-verify-website.sh` (new) | The deploy key (made once, encrypted in Git); the bare domain's DNS record (saved before any change); the exit test |
| Cluster console | chart `cluster-console` 0.1.3 | Log out goes to the Gateway's sign-out; an ended sign-in reloads the page once so the Gateway can send the person to sign in |
| Sign-in | chart `identity` 0.6.1 | Front-channel sign-out for the deployment console, the cluster console, the council and the workspace |
| About page and sign-out address | chart `hello` 0.5.6 | Release v0.2.12; `chat.polyclave.com/polyclave-signout`, which clears the workspace's session |
| Exit tests | `94-verify-website.sh` (new), `87-verify-public-pages.sh` (extended) | The website through the Gateway and in DNS; the sign-out checks for every app |

## Signing out

| Before | Now |
| --- | --- |
| The cluster console's Log out flickered and left the person signed in: it forgot only the console's copy of the sign-in | Log out goes to `kube.polyclave.com/logout`; the Gateway ends the session and lands on the "signed out" page |
| After 30 minutes without activity, the cluster console said "Unreachable" or "Failed to get authentication information" | When a request fails, the console asks the Gateway whether the session has ended; if so it reloads once and the person signs in again. A real outage still shows |
| Signing out of one app left the others signed in until their short sessions expired (up to 5 minutes) | Keycloak's sign-out page signs every app in that browser out at once. Other browsers and devices end within 5 minutes |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| The website runs on the platform, its pages in a private repository | One way to deploy, check and change everything; the pages are the company's own material | [ADR 0025](../../adr/0025-public-website-on-the-platform.md) |
| Pages in ConfigMaps, not in an image | A page change is only a push: no build, no registry login, no pull secret | [ADR 0025](../../adr/0025-public-website-on-the-platform.md) |
| The bare domain's DNS record is kept by a script | external-dns's ownership record for the bare domain would fall outside the zone | [ADR 0025](../../adr/0025-public-website-on-the-platform.md) |
| DNS moves only after the site passes through the Gateway; the old site is retired last | No gap for visitors, and a way back until the move is proven | [ADR 0025](../../adr/0025-public-website-on-the-platform.md) |
| Front-channel sign-out for every app | Signing out should end every session at once, not when each one expires | This write-up |

## Evidence

Deployed from branch `feat/phase-7-3-website` in four steps (the website and DNS; the console's Log out; an ended sign-in; signing out everywhere), each with its runbook and logs in the private operations repository.

The website (`94-verify-website.sh --dns`):

```text
==> Argo CD and the pods
    ok    application website Synced/Healthy at 147cb00 from git@github.com:polyclave/polyclave-website.git
    ok    Argo CD has the website repository's read-only key
    ok    2 website pod(s) ready
    ok    nginx from our mirror
==> The Gateway and the certificates
    ok    certificate apex-tls ready, until 2027-03-18
    ok    certificate wildcard-tls ready, until 2027-03-13
    ok    listener https-apex programmed
    ok    listener http-apex programmed
    ok    route website accepted on https-apex
==> The site through the Gateway (24.144.71.199)
    ok    https://polyclave.com/ 200, the home page, certificate trusted
    ok    all 13 pages the home page links to answer 200
    ok    clean address /about answers 200
    ok    the stylesheet answers 200 text/css
    ok    any other address: the site's own not-found page, 404
    ok    the not-found page never shows the address asked for
    ok    header content-security-policy
    ok    header x-frame-options
    ok    header x-content-type-options
    ok    header strict-transport-security
    ok    header referrer-policy
    ok    the headers are on the not-found answer too
    ok    no software version shown
    ok    http://polyclave.com/ goes to https (301)
    ok    https://www.polyclave.com/ goes to https://polyclave.com/ (301)
==> DNS
    ok    polyclave.com -> 24.144.71.199 at ns3.digitalocean.com (the Gateway)
    note  a public resolver (1.1.1.1) answers: 24.144.71.199 (cached 3600s more)
    ok    www.polyclave.com -> 24.144.71.199 at ns3.digitalocean.com (the Gateway)
    note  a public resolver (1.1.1.1) answers: 24.144.71.199 (cached 300s more)
Website exit test: PASS
```

The public pages and every app's sign-out (`87-verify-public-pages.sh`):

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
==> Signing out everywhere at once (Phase 7.3 step 4)
    ok    signing out anywhere signs out of argocd (https://deploy.polyclave.com/auth/logout)
    ok    signing out anywhere signs out of cluster-console (https://kube.polyclave.com/logout)
    ok    signing out anywhere signs out of librechat (https://chat.polyclave.com/polyclave-signout)
    ok    signing out anywhere signs out of council-web (https://council.polyclave.com/logout)
    ok    chat.polyclave.com/polyclave-signout clears the workspace's session
    ok    https://deploy.polyclave.com/auth/logout answers (400: no session to end, as expected without signing in)
    ok    https://kube.polyclave.com/logout answers (302)
    ok    https://council.polyclave.com/logout answers (302)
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
    ok    the console's Log out goes to the Gateway's sign-out
    ok    an ended sign-in leads back to sign-in, not to 'Unreachable'
    ok    kube.polyclave.com/logout ends the session: https://auth.polyclave.com/realms/polyclave/protocol/openid-connect/logout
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

One new namespace and one new secret (Argo CD's read-only key for the website repository); no new database. The exit tests call no model.

## Next

Phase 7.4: the Tensor pack, run as a Full council in a zero-retention folder.
