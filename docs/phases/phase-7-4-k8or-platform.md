# Phase 7.4: the platform becomes its own project (v0.2.13)

**Document version:** 1.0 · **Date:** Dec 20, 2026 · **Author:** Raj Mars Marni · **Release:** v0.2.13

## Goal

The platform Polyclave runs on becomes its own open-source project, [k8or/k8or-platform](https://github.com/k8or/k8or-platform) (Apache 2.0, first release v0.1.0), presented at [k8or.com](https://www.k8or.com) and usable for any application. Polyclave becomes one application on it, and this repository keeps only Polyclave.

Exit test: every existing check passes unchanged, with Argo CD reading the platform from k8or-platform and Polyclave from this repository, and nothing that ran before recreated along the way (one exception, below, recorded as it happened).

## What was built

| Step | What changed |
| --- | --- |
| 1 | `k8or/k8or-platform` created from this repository with the history of every platform file: the cluster stack, the app of apps, the platform's charts and values, the mirror, the scripts, the platform's ADRs |
| 2 | The platform's root chart takes a deployment's settings (domain, registry, encrypted secrets, applications); Polyclave gets its own app of apps, `deploy/apps`. Proof: rendered with Argo CD's own Helm, the new layout gave exactly the Applications that ran |
| 3 | The switch: the root Application reads the platform from k8or-platform; Polyclave's parts move under the new Application `polyclave`. Pruning was paused while they moved, and turned back on only when nothing was left to prune |
| 4a | The platform's scripts run from k8or-platform for a deployment named in `~/.polyclave/do.env` (`K8OR_DEPLOY`); the mirror list splits into the platform's and Polyclave's |
| 4b | This repository becomes app-only: Polyclave's charts, values and secrets move under `deploy/`, and everything k8or-platform holds is removed from here |
| Cluster | The cluster's settings and encrypted secrets move to a repository of the cluster's own (private), which lists Polyclave as one application. Argo CD reads it with a read-only deploy key |
| k8or.com | The site k8or.com runs on the same cluster in its own namespace, from its own private repository, with its own certificates; its Platform page describes every component and links each decision record |

Polyclave on the platform today:

```
k8or-platform (public)          the cluster's settings (private)        polyclave (public)
  platform/apps  ── root ──────▶  which applications, domain, secrets ──▶ deploy/apps
  charts, scripts, mirror         read with a read-only key               deploy/charts, deploy/values
```

## Decisions

- **Settings, not forks.** Everything that was Polyclave's in the platform became a setting with a neutral default; Polyclave's deployment keeps today's exact names and values, so no resource was renamed (a renamed load balancer would get a new address).
- **Each application's repository holds only itself.** The cluster's list of applications and its secrets live with the cluster, not with any one application.
- **A missing values file stops the sync.** An app no longer falls back to a chart's defaults when a values file is missing; it reports an error and changes nothing.
- **Volumes are kept.** Every volume's disk is retained if its claim is ever deleted, and Argo CD never prunes or deletes a volume claim.
- **The root carries only branches.** The root Application overrides only which branch each source is deployed from; every other setting is read from the settings file, so a change there takes effect on push.

## Problems met, and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| A wait never ended although everything was healthy | Commits that change nothing deployed are marked Synced without a new sync record | The wait checks the sync status at the new commits |
| The first deploy with the new `42` was refused | It replaced the root while Argo CD was updating it | `42` patches the root instead |
| `secrets` read a path that no longer existed after 4b | The root kept a copy of the secrets settings that overrode the file | `42` rebuilt the root; later, the root stopped carrying copies at all |
| The workspace's Deployment, Service and image volume were recreated (Dec 19, 21:19:59 to 21:20:02 UTC) | One render ran from a commit where the moved values file was gone, and the app skipped missing values files: the chart's defaults name objects differently, so ours were pruned and returned three seconds later. The volume held no uploads | Missing values files now stop the sync; volumes are retained and never pruned; the three objects are recorded as recreated |
| The image check could not find Polyclave's own images | Their versions live in Polyclave's `apps/`, not in the cluster's repository | The cluster's settings say where an application's images are built |

The rule this phase taught: **move a file in two commits.** First add the new copy and point everything at it; delete the old one in a later commit, once nothing reads it.

## Evidence

Every runner passed on the cluster: the layout comparisons (21 then 22 Applications, the same in both), the moves comparison (8 moved paths, the same content), the cluster comparison (only `secrets` reads from the cluster's repository, the same files byte for byte), and the snapshot check after each step (every Application and workload the same object, the load balancer the same address, the three workspace objects noted). k8or.com answered from the cluster before its DNS changed, and from public DNS after.

## Cost

No new paid resource: k8or.com uses the cluster's existing load balancer.

## Next

Phase 7.5: the Tensor pack, run as a Full council in a zero-retention folder.
