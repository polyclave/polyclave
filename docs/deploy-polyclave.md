# Deploy Polyclave on DigitalOcean

Polyclave runs on the k8or platform. The platform's guide builds the cluster, Argo CD, the HTTPS entry point, sign-in and the model gateway; this guide adds what is Polyclave's own: its settings, its secrets, its images, the website, and the checks that prove each part works.

## What you need

- Everything the platform's guide asks for: [k8or-platform `docs/deploy-do.md`](https://github.com/k8or/k8or-platform/blob/main/docs/deploy-do.md) (an admin server with the tools, a DigitalOcean account and keys, a domain in DigitalOcean DNS).
- A GitHub account that can publish packages to `ghcr.io/polyclave` (the apps' images and the mirror).
- The model providers' keys the council's seats use, kept in `~/.polyclave/do.env` (never in Git).

## 1. Get both repositories, side by side

```bash
mkdir -p ~/github && cd ~/github
git clone https://github.com/polyclave/polyclave.git
git clone https://github.com/k8or/k8or-platform.git
```

Polyclave's scripts read the platform's settings from `~/github/k8or-platform` (or from `K8OR_PLATFORM`, if you keep it elsewhere).

## 2. The cluster's settings

The cluster keeps its own settings in a repository of its own, next to the others (`~/github/k8or-cluster` for the k8or cluster): `deploy/do/platform-values.yaml` (the domain, the chart registry, where the encrypted secrets are, and the applications it runs, Polyclave's app of apps `deploy/apps` among them) and `deploy/do/secrets/`. For your own cluster, start from k8or-platform's [`examples/deploy-values.yaml`](https://github.com/k8or/k8or-platform/blob/main/examples/deploy-values.yaml) and list Polyclave as an application.

Write `~/.polyclave/do.env` as the platform's guide says (copy `k8or-platform/scripts/do/do.env.example`), and name that settings file:

```bash
K8OR_DEPLOY=~/github/k8or-cluster/deploy/do/platform-values.yaml
```

## 3. Build the platform

Follow the platform's guide from the top, in `~/github/k8or-platform`: check, the state bucket, the cluster, Argo CD, the DNS secret, the mirror (it copies Polyclave's own charts and images too), and the encryption key (`60-setup-sops.sh`, which writes `.sops.yaml` in the cluster's repository). Stop before the deploy (`42-deploy-platform.sh`): Polyclave's secrets come first.

## 4. Polyclave's secrets

From `~/github/polyclave`:

```bash
bash scripts/do/61-write-secrets.sh           # CHANGES files in the cluster's repository: the encrypted secrets
bash scripts/do/67-website-repo-key.sh        # CHANGES: the website repository's read-only deploy key, and its encrypted secret
cd ~/github/k8or-cluster && git add deploy/do/secrets .sops.yaml && git commit -m "Encrypted secrets" && git push
```

`61` writes every secret the platform and Polyclave need into the cluster's repository, encrypted for your age key; nothing in Git is in plain text, and the private key never leaves this server.

## 5. The apps' images

Every app in `apps/` has its own workflow that tests it and publishes `ghcr.io/polyclave/<app>:<VERSION>` (a published version is never overwritten). After the first push, wait for the workflows on GitHub, then make each new package public once.

## 6. Deploy

From `~/github/k8or-platform`:

```bash
bash scripts/do/42-deploy-platform.sh         # CHANGES the cluster: the platform and Polyclave
bash scripts/do/63-grant-db-access.sh         # CHANGES the database: each service's own database user
bash scripts/do/82-gateway-keys.sh            # CHANGES the gateway: each app's own gateway key
bash scripts/do/62-keycloak-breakglass.sh first-password   # (in ~/github/polyclave) READ-ONLY: your one-time first password
```

`42` deploys the platform from the branch k8or-platform is on, and the applications from the branches the cluster's settings name (Polyclave's `revision`). The website's address is set by `bash scripts/do/68-website-dns.sh` (in Polyclave; `--check` is read-only).

## 7. Check every part

From `~/github/polyclave`; each script says on its first line what it does and what it costs:

```bash
bash scripts/do/64-check-mongo-tls.sh         # READ-ONLY: the workspace database's certificate is trusted
bash scripts/do/83-verify-workspace.sh        # READ-ONLY: the workspace at chat.<domain>
bash scripts/do/84-verify-council.sh          # READ-ONLY: one test run, about 10 to 20 cents
bash scripts/do/86-verify-council-web.sh      # READ-ONLY: the council front end
bash scripts/do/87-verify-public-pages.sh     # READ-ONLY: the public pages and signing out everywhere
bash scripts/do/88-verify-smooth.sh           # READ-ONLY: every address behaves
bash scripts/do/89-verify-folders.sh          # CHANGES: test folders and a one-seat run (about a cent)
bash scripts/do/91-verify-catalog.sh          # READ-ONLY: the catalog
bash scripts/do/92-verify-scenarios.sh        # CHANGES: three short runs as a test identity (a few cents)
bash scripts/do/93-verify-look.sh             # CHANGES: a test identity's look, set then reset
bash scripts/do/94-verify-website.sh          # READ-ONLY: the website at <domain>
```

The platform's own checks (`50`, `70`, `81`) run from `~/github/k8or-platform`.

## Changing something

1. A branch in each repository you change (the same name in each keeps it simple).
2. For Polyclave on a branch: set its `revision` in the cluster's settings to that branch. For the platform: check out its branch in `~/github/k8or-platform`. Then `42-deploy-platform.sh` from k8or-platform, and the checks.
3. A pull request in each repository; merge from the command line (`gh pr merge`).
4. Back to `main` everywhere (Polyclave's `revision` too), `42-deploy-platform.sh` again.

What each phase built, and how it was tested: [`docs/phases/`](phases/README.md).
