# Phase 2: GitOps and HTTPS

**Release:** v0.2.1 · **Completed:** Dec 13, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 2 makes Git the only way anything is installed in the cluster, and gives the platform one public HTTPS entry point. After a one-time install of Argo CD, every component (Argo CD itself included) is installed and kept in step from this repo. Every chart and container image comes from our own mirror, never from upstream. The test page at `https://app.polyclave.com` proves the whole path: DNS, load balancer, Gateway, certificate, route, service.

## How a request reaches the cluster

```mermaid
flowchart LR
  user["Browser"] -->|"app.polyclave.com"| dns["DigitalOcean DNS<br/>A record written by external-dns"]
  dns --> lb["DigitalOcean load balancer<br/>created by Envoy Gateway"]
  lb --> gw["Gateway polyclave<br/>*.polyclave.com<br/>HTTP 80 redirects, HTTPS 443"]
  cert[("Certificate *.polyclave.com<br/>Let's Encrypt via DNS-01")] -.-> gw
  gw -->|"HTTPRoute hello"| svc["Service hello"] --> pods["Pods: test page, 2 replicas"]
```

## How Git reaches the cluster

```mermaid
flowchart TB
  git["GitHub: polyclave/polyclave<br/>the branch being deployed"] --> root["Root Application polyclave-platform<br/>platform/apps"]
  mirror[("ghcr.io/polyclave<br/>charts and images, public")] -.->|"every chart and image"| apps
  root --> apps
  subgraph apps["Applications, in sync waves"]
    w0["wave -1: argocd (manages itself)"] --> w1["wave 0: envoy-gateway"] --> w2["wave 1: cert-manager, external-dns"] --> w3["wave 2: gateway"] --> w4["wave 3: hello"]
  end
```

`scripts/do/42-deploy-platform.sh` points the root Application at the branch you are on, after checking it is pushed and that every image comes from the mirror. Each wave waits until the one before is healthy.

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Argo CD | 3.6.6 (chart 10.20.9) | Installs everything from Git; upgrades itself. Web page private until sign-in arrives in Phase 3 |
| Envoy Gateway | 1.10.1, Envoy proxy 1.40.2 | Gateway API types and controller; creates one DigitalOcean load balancer for the whole platform |
| cert-manager | 1.21.3 | One wildcard certificate for `*.polyclave.com` from Let's Encrypt, proved through DNS-01; renews it automatically |
| external-dns | 0.20.0 (chart 1.20.0) | Writes DNS records for routes that opt in; only adds and updates, never deletes, never touches records it did not create |
| Gateway (`platform/charts/gateway`) | ours | GatewayClass, Gateway for `*.polyclave.com`, HTTP-to-HTTPS redirect, Let's Encrypt staging and production issuers |
| Test page (`platform/charts/hello`) | ours | `app.polyclave.com`; replaced by the workspace in Phase 5 |
| Mirror (`ghcr.io/polyclave`) | 4 charts, 12 images | Copies of every chart and image the platform runs, public so clusters pull without credentials |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| Argo CD app of apps, with chart versions in one file | Git is the only way in; one place to change a version | [ADR 0010](../../adr/0010-gitops-and-https-entry-point.md) |
| Gateway API with Envoy Gateway | ingress-nginx was retired in March 2026; one entry point for every service | [ADR 0010](../../adr/0010-gitops-and-https-entry-point.md) |
| One wildcard certificate through DNS-01 | No inbound HTTP needed, same on every cloud's DNS, no per-service certificates | [ADR 0010](../../adr/0010-gitops-and-https-entry-point.md) |
| external-dns opt-in and append-only | The website and mail records in the same zone can never be changed by the cluster | [ADR 0010](../../adr/0010-gitops-and-https-entry-point.md) |
| A separate Domains-only token in the cluster | If it leaked it could only change DNS records | `scripts/do/41-create-dns-secret.sh` |
| Public mirror on GitHub Container Registry | Clusters, and anyone following our docs, pull without credentials | [ADR 0009](../../adr/0009-mirror-and-pin-open-source-components.md) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| Image copies failed at random during the mirror | Registries drop connections now and then, and the script hid crane's error | The mirror retries each copy three times and shows the real error |
| Mirrored packages could not be made public | New GitHub packages start private, and the organization did not allow public packages | Allowed public packages in the organization settings, then made the 16 packages public once |
| external-dns restarted in a loop: `got 'digitalocean'` | external-dns 0.21 and later no longer include DigitalOcean DNS | Held external-dns at 0.20.0, the last release with it built in; to be revisited when a maintained webhook provider exists |
| The deploy script's wait stopped with `Unable to connect to the server: EOF` | The cluster API dropped one connection | The wait and the exit test retry instead of stopping |
| envoy-gateway flickered between OutOfSync and Synced | Its setup job writes a CA bundle into its webhook on each sync | Argo CD ignores that one field |

## Evidence

Deployed from branch `feat/phase-2-gitops`:

```text
==> Components
    ok    argocd
    ok    cert-manager
    ok    envoy-gateway
    ok    external-dns
    ok    gateway
    ok    hello
    ok    polyclave-platform

==> Certificate for *.polyclave.com
    ok    issued: 2027-03-13 expiry

==> HTTPS
    ok    https://app.polyclave.com serves the test page with a trusted certificate
    ok    http://app.polyclave.com redirects to HTTPS

Phase 2 exit test: PASS
```

Every script run is also kept in `~/.polyclave/logs/` on the admin server.

## Cost

Phase 2 adds one DigitalOcean load balancer, billed monthly at DigitalOcean's current price, on top of [Phase 1](phase-1-cluster.md). The mirror on GitHub Container Registry is free for public packages. Everything else runs on the existing nodes.

## Rebuild or remove

Rebuild with [`docs/deploy-do.md`](../deploy-do.md), section 7. Remove the platform (and its load balancer) with `kubectl -n argocd delete application polyclave-platform` before destroying the cluster, because OpenTofu does not know about the load balancer Kubernetes created.

## Next

Phase 3: secrets as SOPS-encrypted files in Git, Keycloak sign-in, Argo CD and a Kubernetes dashboard (Headlamp) behind sign-in, and k9s on the admin server.
