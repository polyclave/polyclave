# Phase 3: Secrets and sign-in

**Release:** v0.2.2 · **Completed:** Dec 14, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 3 puts every secret in Git, encrypted, and puts one sign-in in front of every console. Keycloak at `https://auth.polyclave.com` signs people in; administrators use a password and a passkey or security key. Argo CD, the Keycloak admin console and the new cluster console (Headlamp at `https://kube.polyclave.com`) are all reached over the internet, with no tunnels and no `localhost`. Keycloak's own master realm is closed to the internet and reached only through a recorded break-glass path from the admin server. The procedures for administrators are in the [administrator handbook](../admin/README.md).

## How a secret reaches the cluster

```mermaid
flowchart LR
  server["Admin server<br/>61-write-secrets.sh"] -->|"encrypts with the age public key"| file["platform/secrets/do/*.sops.yaml<br/>in Git, encrypted"]
  file -->|"Argo CD syncs"| cr["SopsSecret resources"]
  key[("age private key<br/>admin server, cluster secret,<br/>password manager")] -.-> op
  cr --> op["sops-secrets-operator<br/>decrypts in the cluster"] --> sec["Kubernetes Secrets<br/>DNS token, database login,<br/>Keycloak and Argo CD secrets"]
```

## How a person signs in

```mermaid
flowchart TB
  user["Browser"] --> gw["Gateway *.polyclave.com"]
  gw -->|"argocd."| argo["Argo CD"]
  gw -->|"kube."| hl["Headlamp"]
  gw -->|"auth. /realms/polyclave, /admin/polyclave<br/>rate limited per visitor"| kc["Keycloak, realm polyclave"]
  gw -->|"auth. /realms/master, /admin/master"| nf["404"]
  argo -->|"Log in via Keycloak"| kc
  hl -->|"Sign In"| kc
  kc -->|"password, then passkey<br/>(group platform-admins)"| tok["ID token: email, groups, team_role"]
  tok --> argo
  tok --> hl -->|"the person's own token"| api["Kubernetes API<br/>trusts Keycloak (DigitalOcean cluster SSO)"]
  api -->|"do-role-name:platform-admin"| rbac["cluster-admin"]
  bg["Admin server<br/>62-keycloak-breakglass.sh"] -.->|"kubectl exec, recorded"| master["master realm"]
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| SOPS and age | sops 3.13.3 | Secrets as encrypted files in Git; only the age private key decrypts them |
| sops-secrets-operator | 0.22.5 (chart 0.30.2) | Turns the encrypted files into Kubernetes Secrets inside the cluster |
| Keycloak operator | 26.8.2, vendored | Runs Keycloak from a `Keycloak` resource |
| Keycloak | 26.8.2 | Sign-in at `auth.polyclave.com`, on the managed PostgreSQL database |
| keycloak-config-cli | 6.6.0 | Applies the realm from Git after every sync: sign-in flow, lockout, sessions, records, clients |
| Rate limits | Envoy Gateway global rate limit, Redis 8.6.4 | Per-visitor limits on the sign-in pages |
| Argo CD sign-in | Argo CD 3.6.6 | Keycloak only; the built-in admin login is off |
| Headlamp | 0.46.0 | Cluster console at `kube.polyclave.com`; each person acts as themselves |
| Cluster sign-in | DigitalOcean cluster SSO, OpenTofu `sso` block | The Kubernetes API trusts Keycloak tokens; token sign-in stays on for the admin server |
| k9s | 0.60.0 | Terminal cluster console on the admin server |

## Sign-in controls

| Control | Setting |
| --- | --- |
| Second factor for administrators | Passkey or security key only; two keys on different devices recommended |
| Lockout | 5 wrong passwords lock the account, from 1 minute up to 15 |
| Rate limits per visitor | 20 sign-in submissions, 60 token requests, 600 requests a minute |
| Sessions | 30 minutes idle, 10 hours at most; access tokens 5 minutes |
| Records | Sign-ins, failures and admin changes kept 90 days; break-glass uses logged on the admin server |
| Self-registration | Off |
| Master realm | 404 from the internet; break-glass from the admin server only, password rotated after every use |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| SOPS with age, decrypted in the cluster | Secrets change through Git like everything else; a new cluster needs only the age key | [ADR 0011](../../adr/0011-secrets-and-sign-in.md) |
| Keycloak on the managed database | One sign-in for every console and, later, the workspace | [ADR 0011](../../adr/0011-secrets-and-sign-in.md) |
| Every console over the internet, passkeys for administrators | Works from anywhere; a stolen password alone reaches nothing, and passkeys cannot be phished | [ADR 0012](../../adr/0012-admin-access-over-the-internet.md) |
| Realm declared in Git, applied by keycloak-config-cli | The sign-in rules cannot drift through console clicks | [ADR 0012](../../adr/0012-admin-access-over-the-internet.md) |
| Master realm closed, break-glass through `kubectl exec` | The all-powerful account is never exposed, and every use is recorded | [ADR 0012](../../adr/0012-admin-access-over-the-internet.md) |
| Headlamp with cluster sign-in through Keycloak | Each person acts as themselves in the cluster, with no kubeconfig files on laptops | [ADR 0013](../../adr/0013-cluster-console-and-cluster-sign-in.md) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| Keycloak stopped at its first start: `'--optimized' flag used for first ever server start` | The operator starts Keycloak optimized by default | `startOptimized: false` |
| Keycloak could not create its tables: `permission denied for schema public` | PostgreSQL 15 and later no longer let every user create tables in `public` | `63-grant-db-access.sh` grants each app user its schema |
| The grant script was refused: `password authentication failed for doadmin` | doctl hides passwords unless asked | `doctl databases connection --show`, with a check for hidden output |
| The account page showed "Something went wrong" (401) | The first administrator was imported without the realm's default roles | The realm in Git grants `default-roles-polyclave` |
| The mirror stopped: keycloak-operator exists with different content | Keycloak rebuilt the same tag upstream | The mirror keeps our tested copy and warns; newer builds come in only through a new tag |
| Every HTTPS address reset the connection after the deploy | Envoy was told to expect the PROXY protocol, which the load balancer never turned on | Removed it: the load balancer already passes each visitor's address, so the rate limits work without it |
| The admin console was reachable only through a tunnel | Part 1 kept it private on `localhost` | Part 2 publishes the polyclave admin console behind passkeys and closes only the master realm |

## Evidence

Deployed from branch `feat/phase-3-identity`:

```text
==> Keycloak
    ok    Keycloak is ready
    ok    realm polyclave applied from Git (job realm-config)
    ok    sign-in uses the polyclave browser flow
    ok    lockout after repeated failed sign-ins is on
    ok    sign-in and admin events are recorded
    ok    self-registration is off
    ok    platform admins must use a passkey or security key

==> Public addresses
    ok    master realm closed to the internet: /realms/master/.well-known/openid-configuration (404)
    ok    master realm closed to the internet: /admin/master/console/ (404)
    ok    master realm closed to the internet: /admin/realms/master/users (404)
    ok    polyclave admin console at https://auth.polyclave.com/admin/polyclave/console/
    ok    sign-in pages rate limited per address (429 past 20 a minute)
    ok    Argo CD at https://argocd.polyclave.com offers sign-in with Keycloak
    ok    Argo CD refuses anonymous requests (401)
    ok    Argo CD local admin login is off

Phase 3 exit test: PASS
```

Then by hand: sign-in to Argo CD, the Keycloak admin console and Headlamp with a password and a passkey; Headlamp shows the nodes, workloads and logs. Every script run is also kept in `~/.polyclave/logs/` on the admin server.

## Cost

Nothing new is billed. Keycloak, the operators, Redis and Headlamp run on the existing nodes, and Keycloak uses the existing PostgreSQL database.

## Rebuild or remove

Rebuild with [`docs/deploy-do.md`](../deploy-do.md), section 8, after sections 1 to 7. Before removing the cluster, keep the age key in your password manager: without it, the encrypted secrets in Git cannot be read again.

## Next

Phase 4: the model gateway (LiteLLM) on the existing `litellm` database, with Keycloak sign-in, as the only path to every model.
