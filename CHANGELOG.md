# Changelog

Every release of the Polyclave platform, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases are numbered as in [`docs/phases/`](docs/phases/README.md): each phase of v0.2 is one release. Each entry links the phase write-up, which has the details, the decisions and the evidence. Author: Raj Mars Marni.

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
