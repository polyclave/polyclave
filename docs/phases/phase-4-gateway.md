# Phase 4: Model gateway

**Release:** v0.2.4 · **Completed:** Dec 15, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 4 gives the platform one door to every model. LiteLLM runs inside the cluster and answers for seven council seats and a clerk, from two providers: DigitalOcean serverless inference (Anthropic, OpenAI, Kimi, DeepSeek, GLM, Qwen) and Google's Gemini API. Apps call it with their own keys and monthly budgets; the provider keys never leave it. It has no public address, it keeps no prompt text, and the whole platform's spending is capped at $100 a month. No GPUs: the models are hosted by the providers. Day-to-day use is in the [administrator handbook](../admin/README.md#model-gateway).

## How a request reaches a model

```mermaid
flowchart LR
  app["An app in the cluster<br/>(Phase 5: the workspace)"] -->|"its own gateway key"| gw["LiteLLM<br/>models namespace<br/>no public route"]
  admin["Admin server<br/>80-gateway.sh"] -.->|"kubectl exec, master key stays in the pod"| gw
  gw -->|"DO_INFERENCE_KEY"| do["DigitalOcean serverless inference<br/>prepaid balance"]
  gw -->|"GEMINI_API_KEY"| g["Google Gemini API<br/>paid tier"]
  do --> m1["Claude Opus 5.5 · GPT-6.1 Sol · Kimi K3.1 Pro<br/>DeepSeek V4 Pro · GLM-5.3 · Qwen3.8-Max"]
  g --> m2["Gemini 4 Carbon"]
  gw --> db[("PostgreSQL: litellm<br/>keys, budgets, spend<br/>(no prompt text)")]
```

## The council

| Seat | Model | Provider | Price, $ per 1M tokens (in / out) |
| --- | --- | --- | --- |
| 1 | Claude Opus 5.5 | DigitalOcean | 4.00 / 20.00 |
| 2 | GPT-6.1 Sol | DigitalOcean | 2.00 / 10.00 |
| 3 | Gemini 4 Carbon | Google | 5.00 / 30.00 (estimate, to verify) |
| 4 | Kimi K3.1 Pro | DigitalOcean | 2.00 / 10.00 |
| 5 | DeepSeek V4 Pro | DigitalOcean | 1.32 / 3.96 |
| 6 | GLM-5.3 | DigitalOcean | 1.40 / 4.40 |
| 7 | Qwen3.8-Max | DigitalOcean | 2.00 / 6.00 |
| clerk | DeepSeek V4 Pro (for now) | DigitalOcean | 1.32 / 3.96 |

Seats, model IDs and prices are in `platform/charts/models/values.yaml`; the gateway counts spend from those prices.

## What was built

| Component | Version | Role |
| --- | --- | --- |
| LiteLLM | 1.113.4 | The gateway: one OpenAI-compatible API for every model, app keys, budgets, spend records |
| Gateway database | managed PostgreSQL 17, `litellm` database | Keys, budgets and spend, created in Phase 1 |
| Gateway secret | SOPS-encrypted `litellm-env` | Master and salt keys (generated), database login, the two provider keys |
| `80-gateway.sh` | | Status, spend, a question to one model, app keys |
| `81-verify-gateway.sh` | | The exit test: every seat answers |
| `42-deploy-platform.sh` | updated | Waits for the pushed commit, not Argo CD's cached copy |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| LiteLLM as the only door to models | One place to add, swap, price or cut off a model; apps never hold provider keys | [ADR 0014](../../adr/0014-model-gateway.md) |
| Hosted models on DigitalOcean and Google, no GPUs yet | Seven makers' models at once, pay per use, no hardware | [ADR 0014](../../adr/0014-model-gateway.md) |
| Internal only | Only apps in the cluster need it; administrators reach it through `kubectl` | [ADR 0014](../../adr/0014-model-gateway.md) |
| Platform budget plus per-app budgets; prepaid provider balances | Three independent spending limits | [ADR 0014](../../adr/0014-model-gateway.md) |
| No prompt text stored | The first user is confidential research | [ADR 0014](../../adr/0014-model-gateway.md) |

## Problems met and how they were fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| GPT and the clerk refused (403) | The DigitalOcean key allows only the models ticked when it was made | Seat 2 moved to a model on the key; the clerk uses DeepSeek V4 Pro until a key includes DeepSeek V4 Flash |
| Gemini 4 Argon not found (404) | Google closed it to new API users | Seat 3 moved to Gemini 4 Carbon |
| Every DigitalOcean model "account blocked" (402) | Serverless inference needs a prepaid balance | Prepaid balance added; auto-reload left off as a further cap |
| Gemini "quota exceeded" (429) | The free tier gives this model no quota | Billing turned on for the key's project (paid tier) |
| GPT-6.1 Sol still refused (403) | DigitalOcean spells this ID with dashes (`openai-gpt-6-1-sol`) | ID corrected; IDs are now taken from the provider's model list |
| The test ran against the old model list | Argo CD reported "Synced" against its cached copy of the repo | `42-deploy-platform.sh` now refreshes every application and waits for the pushed commit |

## Evidence

Deployed from branch `feat/phase-4-gateway`:

```text
==> Gateway
    ok    Argo CD application models: Synced/Healthy
    ok    gateway running
    ok    gateway database connected

==> Safety
    ok    prompt and answer text is never stored
    ok    platform budget: $100 a month
    ok    no public route to the gateway
    ok    https://models.polyclave.com does not reach the gateway (000)

==> The council answers (one short question to each model)
    ok    claude-opus-5.5    answered "ready" in 2s
    ok    gpt-6.1-sol        answered "ready" in 2s
    ok    gemini-4-carbon    answered "ready" in 4s
    ok    kimi-k3.1-pro      answered "ready" in 1s
    ok    deepseek-v4-pro    answered "ready" in 1s
    ok    glm-5.3            answered "ready" in 4s
    ok    qwen3.8-max        answered "ready" in 1s
    ok    clerk              answered "ready" in 1s

==> Spend recorded
    ok    $0.010610 spent this month, recorded per model

Phase 4 exit test: PASS
```

## Cost

Usage only, from prepaid or billed provider accounts: the whole exit test costs about one cent. The gateway runs on the existing nodes and database. Spending is capped three ways: the gateway's $100 monthly budget, each app's own budget, and the DigitalOcean prepaid balance with auto-reload off.

## Before confidential work

Each provider's data terms are checked and recorded before Tensor material goes through: what is kept, for how long, and whether it is used for training. The gateway itself keeps no prompt text.

## Next

Phase 5: the workspace. LibreChat with Keycloak sign-in, its own gateway key, then the council and the Tensor pack.
