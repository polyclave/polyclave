# Phase 5: Workspace and council

**Release:** v0.2.5 · **Completed:** Dec 16, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 5 puts the council in front of people. The research workspace (LibreChat) runs at `https://chat.polyclave.com`: people sign in only through Keycloak, and only those with the realm role `workspace-user` get in. New chats open on the **Council**: our own service sends one brief to all seven seats at once, each answering from its role, then the clerk sums up where they agree, where they differ and what to do. Every run is kept as a decision record. Neither the workspace nor the council holds a provider key: both reach models only through the gateway, each with its own key and monthly limit. Conversations and records stay in managed databases on the private network. What each provider keeps of a prompt is now recorded per seat. Day-to-day use is in the [administrator handbook](../admin/README.md#workspace).

## How a brief becomes a decision record

```mermaid
flowchart LR
  person["A person<br/>(role workspace-user)"] -->|"passkey or password"| kc["Keycloak<br/>auth.polyclave.com"]
  person -->|"https"| lc["LibreChat<br/>chat.polyclave.com<br/>(Gateway: rate limits)"]
  kc -.->|"OIDC, PKCE"| lc
  lc --> mongo[("MongoDB<br/>polyclave-mongo<br/>conversations")]
  lc -->|"COUNCIL_API_KEY"| council["Council service<br/>council namespace<br/>no public route"]
  lc -->|"its own key: one seat"| gw["Model gateway<br/>LiteLLM"]
  council -->|"its own key: 7 seats at once, then the clerk"| gw
  council --> pg[("PostgreSQL: council<br/>decision records")]
  gw --> seats["Architecture · Regulatory · Economics · Market<br/>Red team · Operations · Evidence · clerk"]
```

## The council

| Seat | Role | Model | What the provider keeps (ADR 0016) |
| --- | --- | --- | --- |
| 1 | Architecture | Claude Opus 5.5 | nothing (zero retention) |
| 2 | Regulatory | GPT-6.1 Sol | unconfirmed |
| 3 | Economics | Gemini 4 Carbon | logged 55 days, not trained on |
| 4 | Market | Kimi K3.1 Pro | nothing (run by DigitalOcean) |
| 5 | Red team | DeepSeek V4 Pro | nothing (run by DigitalOcean) |
| 6 | Operations | GLM-5.3 | nothing (run by DigitalOcean) |
| 7 | Evidence | Qwen3.8-Max | nothing (run by DigitalOcean) |
| clerk | Sums up | DeepSeek V4 Pro | nothing (run by DigitalOcean) |

Roles 1 to 5 carry over the v0.1 role cards; Operations and Evidence are new. Roles, the clerk's instructions and the limits are in `platform/charts/council/files/council.yaml`.

## What was built

| Component | Version | Role |
| --- | --- | --- |
| LibreChat | 0.8.9 (chart 3.2.4), mirrored | The workspace at `chat.<domain>`; official chart, no code changes |
| MongoDB | DigitalOcean managed, 8, `db-s-1vcpu-1gb` | LibreChat's conversations; private network, cluster-only firewall, TLS verified |
| Workspace route | local chart `workspace` | `chat.<domain>`, 15-minute requests for long answers, 20 sign-in and 600 total requests a minute per visitor |
| Keycloak client `librechat` | realm config | Confidential with PKCE; realm role `workspace-user`, group `workspace-users`; `platform-admin` makes a LibreChat administrator |
| Council service | 0.1.1, `ghcr.io/polyclave/council`, built by CI | One brief to seven seats, the clerk's summary, decision records; internal only |
| Council database | managed PostgreSQL 17, `council` database | Decision records (table `council_runs`) |
| App gateway keys | `appKeys` in the models chart | The workspace and the council each have their own key, $100 a month each, inside the platform's budget |
| Scripts | `64`, `82`, `83`, `84`, `85` | MongoDB TLS check; register app keys; workspace and council exit tests; recent council runs |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| LibreChat from its official chart, uncustomized | A working workspace now; our own look comes with the council front end (Phase 6) | [ADR 0015](../../adr/0015-workspace.md) |
| Keycloak as the only way in, by realm role | One sign-in, one access rule, passkeys for admins; adding a person is a group membership | [ADR 0015](../../adr/0015-workspace.md) |
| Managed MongoDB over the chart's bundled one | Backups and patching by DigitalOcean; the bundled images are no longer published under their old names | [ADR 0015](../../adr/0015-workspace.md) |
| Our own council service, not LibreChat features | One brief to seven roles, a clerk, and a stored record; LibreChat cannot do that | [ADR 0017](../../adr/0017-council-service.md) |
| Confidential material only to zero-retention seats | GPT-6.1 Sol's terms are unconfirmed and Gemini keeps prompts 55 days | [ADR 0016](../../adr/0016-provider-data-terms.md) |
| Search, Redis and RAG off; share links off | Fewer moving parts; conversations are research material | [ADR 0015](../../adr/0015-workspace.md) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| `tofu apply` failed reading the MongoDB CA (404) | DigitalOcean publishes no private CA for MongoDB clusters | MongoDB is verified against the public authorities; `64-check-mongo-tls.sh` proves it from inside the cluster |
| LibreChat opened on an empty **My Agents** view | LibreChat's default view | New chats open on the Council (a default model spec) |
| Exit test: `doctl databases firewalls list` has no `--format` | doctl differs per command | Reads the rules as JSON |
| The council image push was `denied` | A new organization package had not given the repository write access | Repository given write access to the package; the build was rerun |
| The clerk returned an empty answer; Kimi gave no answer | Reasoning models think before writing, and the thinking used up the token limit | More room per seat and for the clerk, one retry with twice the room, a plain message if it still runs out (council 0.1.1) |

## Evidence

Deployed from branch `feat/phase-5-council`:

```text
==> Council service
    ok    Argo CD application council: Synced/Healthy
    ok    council running and ready (database reachable)
    ok    image ghcr.io/polyclave/council:0.1.1, built from apps/council
    ok    no public route in namespace council
    ok    https://council.polyclave.com does not reach it (000)

==> Keys
    ok    council gateway key registered: $0.3895 spent of $100.0 a month, 8 models allowed
    ok    calls without the council key are refused (401)

==> A full council run (one short test brief; one to three minutes)
    ok    Architecture  answered in 5.6s
    ok    Regulatory    answered in 9.9s
    ok    Economics     answered in 25.4s
    ok    Market        answered in 7.9s
    ok    Red team      answered in 9s
    ok    Operations    answered in 5.4s
    ok    Evidence      answered in 4.7s
    ok    all 7 seats answered and the clerk summed up ($0.0974)
    ok    decision record d431b595-99bb-47cf-855c-6e2f5a89f3b5 stored and read back
    ok    2 council run(s) from the workspace by a signed-in person

Phase 5 council exit test: PASS
```

The workspace exit test (`83-verify-workspace.sh`) passed with 23 checks, among them: sign-in only through Keycloak with PKCE, password sign-in and sign-up refused, share links off, MongoDB private with TLS verified, and a model outside the council refused (403).

Council runs from the workspace, from `85-council-runs.sh`:

```text
When (UTC)            Status    Seats  Cost       Time   Run id
2026-12-16 20:24:36   complete  7/7    $0.0954    30s    010576f6-d89c-4c73-9d2b-4855a1d279b4
2026-12-16 20:21:16   complete  7/7    $0.1497    58s    5ba72f5f-9c71-4a01-ab75-f19f73ce1b55
2026-12-16 20:01:20   partial   6/7    $0.1408    62s    c30e8098-391a-4032-95ff-b5c8157ace2b
```

The partial run is from before council 0.1.1.

## Cost

New monthly charges: the managed MongoDB (about $15) and LibreChat's 5 GB picture disk (about $0.50). The council service and LibreChat run on the existing nodes; the council database is on the existing PostgreSQL. A council run costs about 10 to 20 cents of model usage, inside each app's $100 monthly limit and the platform's $100 budget.

## Next

Phase 6: our own council front end, designed for the council (three concepts are drafted). Phase 7: the Tensor pack, with a council of zero-retention seats only.
