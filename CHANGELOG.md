# Changelog

Every release of the Polyclave platform, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases are numbered as in [`docs/phases/`](docs/phases/README.md): each phase of v0.2 is one release. Each entry links the phase write-up, which has the details, the decisions and the evidence. Author: Raj Mars Marni.

## [v0.2.13] - 2026-12-20

Phase 7.4: the platform becomes its own project, k8or-platform; Polyclave is one application on it. [Write-up](docs/phases/phase-7-4-k8or-platform.md)

### Changed
- The platform (the cluster stack, the app of apps, the platform's charts, values and scripts, the mirror, and its ADRs 0003 to 0007, 0009 to 0014, 0016, 0019, 0020 and 0025) moved to [k8or/k8or-platform](https://github.com/k8or/k8or-platform) (Apache 2.0, v0.1.0) with its history. Argo CD reads it from there.
- This repository holds only Polyclave: its app of apps in `deploy/apps`, its charts in `deploy/charts`, the workspace's values in `deploy/values`, its scripts for its secrets, apps and checks.
- The cluster's settings and encrypted secrets live with the cluster, in a private repository of its own that lists Polyclave as one application; Polyclave's secret scripts (61, 62, 67) write there.
- Polyclave's own images (the workspace and the base image of its services) have their own mirror list, mirrored with the platform's.
- Missing values files stop a sync instead of falling back to a chart's defaults; every volume's disk is retained and Argo CD never prunes a volume claim.

### Added
- `docs/deploy-polyclave.md`: Polyclave's own steps on the platform.

### Removed
- Everything now in k8or-platform, including the platform's deploy guide, administrator handbook and ADRs (their history is there).

## [v0.2.12] - 2026-12-18

Phase 7.3: the public website on the platform, and signing out. [Write-up](docs/phases/phase-7-3-website.md) · [ADR 0025](adr/0025-public-website-on-the-platform.md)

### Added
- The public website at polyclave.com runs on the platform: namespace `website`, nginx from the mirror, pages in the private repository `polyclave/polyclave-website`, deployed by Argo CD on every change to its main branch with a read-only deploy key (`67-website-repo-key.sh`). Its own "not found" page for any other address; security headers on every answer; www and plain HTTP go to `https://polyclave.com/`.
- Gateway chart 0.4.0: listeners and a certificate for the bare domain, which only the namespace `website` may use.
- `68-website-dns.sh`: the bare domain's DNS record points at the Gateway, saved before any change; `94-verify-website.sh`, the website's exit test; ADR 0025.
- Front-channel sign-out (identity chart 0.6.1): signing out of any app signs out of the deployment console, the cluster console, the council and the workspace at once. The workspace's sign-out address `chat.polyclave.com/polyclave-signout` is served by the hello chart.

### Fixed
- The cluster console's Log out signs out at the Gateway instead of flickering back (cluster-console chart 0.1.2).
- After a sign-in ends, the cluster console sends the person to sign in instead of saying "Unreachable" (cluster-console chart 0.1.3).

### Changed
- `87-verify-public-pages.sh` checks every app's sign-out; hello chart 0.5.6 (About page v0.2.12).

## [v0.2.11] - 2026-12-18

Phase 7.2: the compact workbench. [Write-up](docs/phases/phase-7-2-compact.md) · [ADR 0024](adr/0024-each-persons-look.md)

### Added
- Each person's look: a density (compact, the new default, or comfortable, the earlier look) and a theme (light, the default, dark, or system), chosen in the account menu and kept by the library service (0.4.0, table `preferences`). Every signed-in page opens in the person's look, written on the page by the server.
- Compact layouts: the records list with the folders down the left and a preview pane (`J`, `K`, `Enter`); the record with its points as a table and estimated against actual cost and time; the brief page with the council drawn in the middle; the live session with a panel per seat, a progress line and an events log.
- Exit test `93-verify-look.sh`; ADR 0024.

### Changed
- Council front end 0.8.0: every color in the stylesheets is a variable, set for the four looks in `look.css`; the brief page and the live session follow the theme instead of always being dark; phones always get the comfortable layout.
- Council service 0.8.0: each record's summary says its scenario, its number of points and the person's calls so far (counts only).

### Fixed
- A scenario card's title row no longer takes the page header's style.

## [v0.2.10] - 2026-12-18

Phase 7.1: service boundaries, model choice and scenarios. [Write-up](docs/phases/phase-7-1-scenarios.md) · [ADR 0022](adr/0022-service-boundaries.md) · [ADR 0023](adr/0023-scenarios-and-calls.md) · [Architecture](docs/architecture.md)

### Added
- The library service (0.3.0), with its own database: folders and their rules, where each record sits, tags, the archive, saved briefs and saved councils. Phase 7.0's folders moved into it with `66-move-folders-to-library.sh`, ids kept.
- The catalog service (0.3.0), with its own database: the models, prices, makers and data terms read from the gateway; typical answers learned from the council's runs; estimates by scenario; the council's monthly budget, checked before every run.
- On the brief page: four scenarios (One model, Draft and check, Focused council, Full council with a cross-examination round), each with its price and time; who answers, with a model picker per seat and for the clerk; the estimate (about, at most, time) and what is left of the month's budget; saved councils and a default council.
- On the record: how the council worked, the points scored for evidence, feasibility and cost to act with the challenge each met, the convener's call on each (accept, reject, edit in their words) and the final decision written from the calls.
- The account menu under the initials; the keyboard shortcuts on `?`.
- Exit tests `91-verify-catalog.sh` and `92-verify-scenarios.sh`; the architecture page; ADRs 0022 and 0023.

### Changed
- Council service 0.7.0: folder rules from the library, prices and budget from the catalog, picked seats and models checked again, scenarios and round 2, scored points, calls and the final decision; the operator's run list carries no text.
- Council front end 0.5.0; the model gateway chart gains each model's maker and the catalog's key.
- `89-verify-folders.sh` checks folders and saved councils through the library.

### Fixed
- Esc closing a dialog no longer also leaves the page.

## [v0.2.9] - 2026-12-17

Phase 7.0: folders, tags and archive. [Write-up](docs/phases/phase-7-0-folders.md) · [ADR 0021](adr/0021-folders.md)

### Added
- Folders for decision records: nested, private or shared, each with a tab and a color; records and saved briefs sit in one folder or in Unfiled.
- Seat rules per folder (allowed seats, zero-retention seats only), inherited and only narrowed below; enforced by the council service for every brief and follow-up, with a copy of the rules kept in each record.
- Confidential folders: only the owner files records, moves them out or makes folders inside.
- Tags (up to 12 per record), the archive (nothing is deleted), saved briefs (drafts).
- A new look for the council's folder pages: home with the folders as a stack of real folders and this month's totals, folder page, record page, dark brief page with a ring of the seats that will read it, phone layouts; a back button, breadcrumbs and keys on every page; changes in place without reloads; hover labels naming the seat and model behind each colored bar.
- Exit test `89-verify-folders.sh`; the council's folder tests run against PostgreSQL in CI.

### Changed
- Council service 0.3.1 (tables `council_folders`, `council_drafts`; new columns on `council_runs`); council front end 0.2.1.
- Existing records start in Unfiled, visible to every member as before.

## [v0.2.8] - 2026-12-17

Phase 6.3: every address behaves well. [Write-up](docs/phases/phase-6-3-fine-tuning.md) · [ADR 0020](adr/0020-every-address-behaves.md)

### Added
- A sign-in check at the Gateway: the workspace and the deployment console never draw their own screen before sign-in.
- One wildcard DNS record and a catch-all route: any made-up address under the domain, and any unknown page of the council, shows the Polyclave "not found" page.
- Exit test `88-verify-smooth.sh`.

### Changed
- Fonts preloaded with the page; the deployment console without its banner or a late font switch.

## [v0.2.7] - 2026-12-17

Phase 6.2: one sign-in and one look. [Write-up](docs/phases/phase-6-2-one-sign-in.md) · [ADR 0019](adr/0019-one-sign-in-one-look.md)

### Added
- One Polyclave sign-in page for every address, passkey first, saying where the sign-in continues to.
- One "signed out" page; signing out of any app ends the session everywhere.
- The cluster console signed in at the Gateway, in the Polyclave look.
- Exit test `87-verify-public-pages.sh`.

### Changed
- The deployment console moved to `deploy.<domain>`; `argocd.<domain>` redirects there.
- The About page names no product; the repository does.

## [v0.2.6] - 2026-12-16

Phase 6.1: the council front end. [Write-up](docs/phases/phase-6-1-council-front-end.md) · [ADR 0018](adr/0018-council-front-end.md)

### Added
- `council.<domain>`: write a brief, watch the seats answer, read the clerk's summary and verdict, keep, search, follow up and print decision records.
- Exit test `86-verify-council-web.sh`.

## [v0.2.5] - 2026-12-16

Phase 5: the workspace and the council. [Write-up](docs/phases/phase-5-workspace-council.md) · [ADR 0015](adr/0015-workspace.md) · [ADR 0016](adr/0016-provider-data-terms.md) · [ADR 0017](adr/0017-council-service.md)

### Added
- The research workspace at `chat.<domain>`, signed in through Keycloak.
- The council service: one brief to every seat, then the clerk's summary; every run kept as a decision record.
- Exit tests `83-verify-workspace.sh` and `84-verify-council.sh`.

## [v0.2.4] - 2026-12-15

Phase 4: the model gateway. [Write-up](docs/phases/phase-4-gateway.md)

### Added
- One door to every model inside the cluster: seven council seats and a clerk, per-app keys and monthly budgets, no prompt text kept, the platform's spending capped.

## v0.2.3

### Added
- The public About page at `app.<domain>` and the Polyclave theme on the sign-in, deployment console and not-found pages.

## [v0.2.2] - 2026-12-14

Phase 3: secrets and sign-in. [Write-up](docs/phases/phase-3-identity.md)

### Added
- Every secret in Git, encrypted; Keycloak signs people in; administrators use a password and a passkey or security key.
- The cluster console; the master realm closed to the internet, with a recorded break-glass path.

## [v0.2.1] - 2026-12-13

Phase 2: GitOps and HTTPS. [Write-up](docs/phases/phase-2-gitops.md)

### Added
- Argo CD installs and keeps every component in step from this repository; charts and images only from our own mirror.
- One public HTTPS entry point through the Gateway.

## [v0.2.0] - 2026-12-11

Phase 1: the Kubernetes cluster on DigitalOcean. [Write-up](docs/phases/phase-1-cluster.md)

### Added
- A private network, a Kubernetes cluster, a managed PostgreSQL database and storage, all created by OpenTofu from this repository and operated from a hardened admin server.

[v0.2.9]: ../../releases/tag/v0.2.9
[v0.2.8]: ../../releases/tag/v0.2.8
[v0.2.7]: ../../releases/tag/v0.2.7
[v0.2.6]: ../../releases/tag/v0.2.6
[v0.2.5]: ../../releases/tag/v0.2.5
[v0.2.4]: ../../releases/tag/v0.2.4
[v0.2.2]: ../../releases/tag/v0.2.2
[v0.2.1]: ../../releases/tag/v0.2.1
[v0.2.0]: ../../releases/tag/v0.2.0
