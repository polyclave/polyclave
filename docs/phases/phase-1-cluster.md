# Phase 1: Kubernetes cluster on DigitalOcean

**Release:** v0.2.0 · **Completed:** Dec 11, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 1 builds the base every later phase runs on: a private network, a Kubernetes cluster, a managed PostgreSQL database and storage, all on DigitalOcean, all created by OpenTofu from this repo, and all operated from a hardened admin server. Nothing was created by hand in the DigitalOcean console.

## What was built

```mermaid
flowchart LR
  you["You: laptop or phone"] -->|"SSH, key only"| admin["Admin server<br/>Ubuntu 24.04, polyclave-admin<br/>tools, repo, keys"]
  admin -->|"OpenTofu and doctl<br/>DigitalOcean API"| do
  subgraph do["DigitalOcean, region sfo3"]
    subgraph vpc["VPC polyclave-sfo3, 10.200.0.0/20"]
      doks["Kubernetes cluster polyclave-do<br/>1.36.6, 3 to 4 nodes<br/>s-4vcpu-8gb-amd"]
      pg[("PostgreSQL 17, polyclave-pg<br/>databases: litellm, keycloak")]
    end
    state[("Spaces: OpenTofu state<br/>private, versioned, encrypted")]
    backups[("Spaces: backups<br/>private, versioned")]
  end
  doks -->|"firewall: only this cluster"| pg
```

| Resource | Name | Details |
| --- | --- | --- |
| VPC | `polyclave-sfo3` | 10.200.0.0/20, chosen not to overlap the account's other networks |
| Kubernetes cluster | `polyclave-do` | DOKS 1.36.6, auto-upgrade off, surge upgrades on, maintenance window Sunday 09:00 UTC |
| Node pool | `general` | 3 nodes, autoscaling to 4, `s-4vcpu-8gb-amd`, Debian 13, containerd 2.3.6 |
| PostgreSQL | `polyclave-pg` | Version 17, `db-s-1vcpu-2gb`, one node, on the private network |
| Databases and users | `litellm`, `keycloak` | For the model gateway (Phase 4) and sign-in (Phase 3) |
| Database firewall | | Admits only the cluster |
| Spaces bucket | `polyclave-tofu-state-<suffix>` | OpenTofu state; private, versioned |
| Spaces bucket | `polyclave-backups-<suffix>` | Velero backups (Phase 6); private, versioned |
| Project | `Polyclave` | Groups the resources in the DigitalOcean console |

## How it is built

```mermaid
flowchart LR
  c00["00 check<br/>READ-ONLY"] --> c10["10 state bucket<br/>CHANGES"] --> c20["20 plan<br/>READ-ONLY"] --> c21["21 apply<br/>CHANGES, costs money"] --> c30["30 verify<br/>READ-ONLY, exit test"]
```

- **Two OpenTofu stacks** in `infra/tofu/do`: `bootstrap` makes the state bucket once; `cluster` makes everything else.
- **Numbered scripts** in `scripts/do`. Each says on its first line whether it is read-only or changes something; those that change something list the changes and ask first. `21-apply-cluster.sh` carries out exactly the plan saved by `20-plan-cluster.sh`, and refuses a plan more than an hour old.
- **One place for each setting.** Versions in `versions.lock`; cluster settings with defaults in `scripts/do/lib.sh`, overridden only in the operator's own `~/.polyclave/do.env`.
- **State is encrypted before it leaves the admin server** (OpenTofu state encryption), because it holds the database passwords.
- **Pinned and checksummed.** The OpenTofu provider is pinned exactly and its checksums are committed in `.terraform.lock.hcl` ([ADR 0009](../../adr/0009-mirror-and-pin-open-source-components.md)).

## The admin server

All work runs from a small Ubuntu droplet built by `scripts/admin` in four scripts: a development account with sudo, then SSH hardening (no root or password login, only that account, firewall with SSH only, automatic security updates), then the pinned tools, each verified against its published checksum, then GitHub sign-in and the repo clone. It is kept separate from any public web server because it holds the keys to the whole account. Long steps run inside `tmux`, so a dropped connection does not stop them.

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| DigitalOcean first, EKS second | Lower cost and faster to learn on; the design keeps the move small | [ADR 0005](../../adr/0005-digitalocean-first-eks-second-gpus-as-node-pools.md) |
| OpenTofu for the cloud, scripts as the interface | One reviewed plan, applied only after confirmation | `infra/tofu/do/README.md` |
| Mirror and pin | Builds keep working when upstream projects change | [ADR 0009](../../adr/0009-mirror-and-pin-open-source-components.md) |
| Deploy from the branch, merge what works | `main` always matches what was tested | [How we work](../../CONTRIBUTING.md#how-we-work) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| The check script failed on Kubernetes version and node size | doctl 2.x dropped `--format` on `kubernetes options` | Read those two answers as JSON with `jq` |
| The cluster failed to create: `region has insufficient capacity` | sfo3 was out of `s-4vcpu-8gb` | Set `PC_NODE_SIZE=s-4vcpu-8gb-amd` in `do.env` (no code change); everything already created was kept, and the second apply added only the rest |
| The check flagged our own VPC as a collision | It did not know the VPC made by the first run | The check skips the VPC named `<name>-<region>` |
| Applying the database users failed with `400 missing user_settings` | The provider tried to correct default user settings with a request the API rejects | `ignore_changes = [settings]` on the PostgreSQL users |
| `doctl` commands typed by hand returned errors | The scripts read the token from `do.env`; the shell did not | `doctl auth init` once on the admin server |

## Evidence

Deployed from branch `feat/phase-1-cluster`, then confirmed from a fresh clone (no changes to plan):

```text
==> Exit test
    ok    every node is Ready
    ok    Kubernetes 1.36 matches K8S_MINOR_DO
    ok    all kube-system pods are Running
    ok    PostgreSQL polyclave-pg is online

Phase 1 exit test: PASS
```

## Cost

The nodes are $56.00 a month each (from the DigitalOcean API at build time), so 3 nodes are $168.00 a month, and $224.00 if the autoscaler adds the fourth. Managed PostgreSQL and Spaces are billed on top at DigitalOcean's current prices. The control plane is free while high availability is off. `scripts/do/90-destroy-cluster.sh` stops the charges.

## Rebuild or remove

Rebuild from a fresh clone with [`docs/deploy-do.md`](../deploy-do.md), steps 1 to 6. Remove with `90-destroy-cluster.sh`, which asks you to type the cluster name; the state bucket is kept.

## Next

[Phase 2](phase-2-gitops.md): Argo CD, HTTPS through the Gateway API, and the first mirrored charts.
