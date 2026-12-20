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
<!-- EVIDENCE:94 -->
```

The public pages and every app's sign-out (`87-verify-public-pages.sh`):

```text
<!-- EVIDENCE:87 -->
```

One new namespace and one new secret (Argo CD's read-only key for the website repository); no new database. The exit tests call no model.

## Next

Phase 7.4: the platform becomes its own project ([write-up](phase-7-4-k8or-platform.md)); then 7.5, the Tensor pack.
