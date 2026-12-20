# Scripts: Polyclave on DigitalOcean

Polyclave runs on the k8or platform ([k8or/k8or-platform](https://github.com/k8or/k8or-platform)). The platform's own scripts (the cluster, Argo CD, the deploy, the encrypted-secrets setup, sign-in checks, the model gateway, the mirror, destroying the cluster) live and run there, in a clone next to this one (`~/github/k8or-platform`). They find the cluster's settings (which list Polyclave) through one line in `~/.polyclave/do.env`:

```bash
K8OR_DEPLOY=~/github/k8or-cluster/deploy/do/platform-values.yaml
```

The scripts here belong to Polyclave itself: its secrets, its apps and their checks. They read the platform's settings from that clone (or from `K8OR_PLATFORM`, if set).

Every script says on its first line whether it is **READ-ONLY** or **CHANGES** something, and writes a copy of its output to `~/.polyclave/logs/<script>-<date>-<time>.log` (outside the repo). Scripts that change something list the changes and ask first; `AUTO_APPROVE=1` skips the question. Run them from the repo root.

| Script | Kind | What it does |
| --- | --- | --- |
| `use-cluster.sh` | READ-ONLY | `source` it to point kubectl in your shell at the cluster |
| `61-write-secrets.sh` | CHANGES repo files | Phase 3: writes the cluster's encrypted secrets in `deploy/do/secrets/` of the cluster's repository (never prints a value) |
| `62-keycloak-breakglass.sh` | not logged; `rotate` CHANGES Keycloak and a secret file | Phase 3: emergency shell in the Keycloak pod (recorded), password rotation after every use, and `first-password` (READ-ONLY) for a new install. See the platform's [administrator handbook](https://github.com/k8or/k8or-platform/blob/main/docs/admin/README.md) |
| `64-check-mongo-tls.sh` | READ-ONLY (one short-lived pod) | Phase 5, before deploying the workspace: the managed MongoDB's TLS certificate is trusted, checked from inside the cluster |
| `66-move-folders-to-library.sh` | CHANGES the library database (reads the council database) | Phase 7.1 step 1, once after deploying the library: copies Phase 7.0's folders, saved briefs and record places into the library, keeping ids; safe to run again; prints counts only |
| `67-website-repo-key.sh` | CHANGES a key file in `~/.polyclave`, a deploy key on GitHub and a repo file | Phase 7.3: the read-only key Argo CD uses for the private website repository: made once, added to GitHub, and written encrypted to the cluster's `deploy/do/secrets/` (never prints the key). Run before the deploy on a rebuild |
| `68-website-dns.sh` | CHANGES DigitalOcean DNS (`--check` READ-ONLY) | Phase 7.3: points `<domain>` at the Gateway and removes www's own record so the wildcard answers for it; saves the records first; never touches mail or other names |
| `83-verify-workspace.sh` | READ-ONLY (costs a fraction of a cent) | Phase 5 exit test: workspace at `chat.<domain>`, Keycloak-only sign-in, private MongoDB over verified TLS, its own gateway key, a person signed in and a conversation saved |
| `84-verify-council.sh` | READ-ONLY (one test run, about 10 to 20 cents) | Phase 5 exit test for the council: own image, internal only, keys enforced, a full council run (every seat and the clerk) stored as a decision record, and a run from the workspace |
| `85-council-runs.sh [N]` | READ-ONLY | The council's recent runs: when, status, seats answered, cost and time; never a brief or an answer |
| `86-verify-council-web.sh` | READ-ONLY | Phase 6.1 exit test: the council front end at `council.<domain>`: own image, Keycloak sign-in with PKCE, nothing without a session, strict browser security headers, the council's API not exposed, and a full run convened from it |
| `87-verify-public-pages.sh` | READ-ONLY | Phase 6.2 exit test: the About page names no product, one Polyclave sign-in page with the passkey first and where it continues to, no app login pages, the deployment console at `deploy.<domain>`, the cluster console signed in at the Gateway with the Polyclave look, every sign-out landing on `app.<domain>/signed-out` |
| `88-verify-smooth.sh` | READ-ONLY | Phase 6.3 exit test: no app screen before sign-in (front door), fonts fetched with the page, the not-found page for any made-up address and for unknown council pages, no cookie for the whole domain |
| `89-verify-folders.sh` | CHANGES (two private test folders, one one-seat run, about a cent; archived at the end) | Folders exit test (Phase 7.0, library service since 7.1): folders, tags and archive in the library; private folders hidden from others; a folder's seat rules from the library enforced by the council service and kept in the record; the council files each record in the library; each service takes only its own key; drafts belong to their author |
| `91-verify-catalog.sh` | READ-ONLY (asks the catalog to read the gateway's model list again) | Phase 7.1 step 2 exit test: the catalog's models, prices and data terms match the models chart; the budget is the council's limit; an estimate before convening; each service takes only its own key; calls no model |
| `92-verify-scenarios.sh` | CHANGES (three short runs as a test identity, a few cents) | Phase 7.1 step 3b exit test: One model, Draft and check (the check reads the draft), Full council (round 2 kept with the record), scored points, only the convener makes the calls, the final decision from the calls |
| `93-verify-look.sh` | CHANGES (sets, then resets, a test identity's look; no model, no cost) | Phase 7.2 exit test: the library keeps each person's density and theme and refuses other values, one person's look is theirs alone, every signed-in page opens in the person's look, the look's API needs a session; the council's summaries carry each record's scenario and call counts, and the compact records list has its folder rail and preview; the compact brief page and live session have their council device, progress line and events log |
| `94-verify-website.sh` | READ-ONLY (`--dns` also requires public DNS to point here) | Phase 7.3 exit test: the website deployed by Argo CD from its private repository, its certificate and listener, every linked page, clean addresses, the site's own not-found page (404, never shows the address), the security headers, HTTP and www sent to `https://<domain>/` |

Step-by-step guide from a fresh clone: [`docs/deploy-polyclave.md`](../../docs/deploy-polyclave.md).
