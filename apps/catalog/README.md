# Catalog service

The models a council can use and what each costs and keeps, how long each model's answers typically are and take, the estimate for a council before it is convened, and the council's budget for the month, in the catalog's own database (`catalog`). Phase 7.1 step 2, [ADR 0022](../../adr/0022-service-boundaries.md).

It has no public address. Only the council service and the council front end call it, at `catalog.catalog.svc:8000`, with the key in `CATALOG_API_KEY`; any other key is refused.

| Path | What it is |
| --- | --- |
| `catalog/rules.py` | The rules, with no database: what a provider keeps in plain words, a model's typical answer, the estimate and whether it fits the budget |
| `catalog/app.py` | The service (FastAPI), its tables, and reading the gateway's model list |
| `tests/` | `python -m pytest -q tests`. The API tests need a throwaway PostgreSQL database: set `CATALOG_TEST_DATABASE_URL` (CI starts one) |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/catalog:<VERSION>`, built from our mirrored Python image, non-root |
| `VERSION` | The image version. Bump it to publish a new image: CI never overwrites a published version |

The deployment is `deploy/charts/catalog`; its secret `catalog-env` (its key, its gateway key and its database address) is written by `scripts/do/61-write-secrets.sh`.

## Where its facts come from

- **Models, prices, makers and data terms** come from the model gateway (`GET /model/info`), which is built from `platform/charts/models/values.yaml` in k8or-platform. That file stays the one place for them. The catalog reads the list on start and every 10 minutes and keeps a copy, so it answers while the gateway restarts. A model that leaves the gateway is kept as inactive, so old records still name it. The catalog calls the gateway with its own key (`catalog` in `appKeys`), which calls no model.
- **Typical answers**: after each run the council reports the run's cost and, for each answer, the model, its tokens and seconds, and whether it answered. Never text. A model's typical answer is the median of its last 50 answers; with no history yet, 1,200 tokens and 15 seconds.
- **Budget**: `CATALOG_BUDGET_USD` (`budgetUsd` in the chart), the same figure as the council key's `maxUsd` in the models chart, less what the council's runs cost this calendar month (UTC).

## The estimate

For a brief of a given length and the seats that would answer it:

- **About:** each seat's input (the brief plus its role prompt) and its model's typical answer length, at its model's prices; plus the clerk, who reads the brief and every answer and is called about one and a half times (the summary, then the record's data).
- **At most:** the same with the answer limits (`seatMaxTokens`, `clerkMaxTokens` in `council.yaml`).
- **Time:** the slowest seat plus the clerk, because the seats answer at the same time.
- **Fits:** "about" is no more than what is left this month. The council refuses a run that does not fit (HTTP 402). **Warn:** "at most" is more than what is left.
- **Allowed:** in a zero-retention folder, whether each model's provider keeps nothing.
- **By scenario** (Phase 7.1): in Draft and check the check reads the draft (its input grows by the draft's typical length) and starts after it (their times add up); in a full council round 2 follows, where each seat reads every answer and writes a challenge about half as long as an answer, in about half the time.

## Endpoints

| Endpoint | Caller | What it does |
| --- | --- | --- |
| `GET /v1/models` | front end | The models: maker, price per 1M tokens in and out, what the provider keeps, typical answer (`?all=true` adds inactive ones; `?brief_chars=N` adds `this_brief_usd`, what one seat on it typically costs for that brief, for the model picker) |
| `POST /v1/models/refresh` | `91-verify-catalog.sh` | Read the gateway's list now |
| `GET /v1/budget` | front end | The month's limit, spent and left; with `?user=` also `you_usd`, what that person's runs cost this month (the account menu) |
| `POST /v1/estimate` | council | `{brief_chars, seats: [{role, model}], clerk: {model}, seat_max_tokens, clerk_max_tokens, zero_retention, scenario}`; `scenario` is `one`, `draft`, `focused` (the default) or `full` |
| `POST /v1/runs` | council | A run or a list: `{run_id, user, at, cost_usd, answers: [{model, kind, role, input_tokens, output_tokens, seconds, ok}]}`; a run already reported changes nothing; any text sent along is dropped |
| `/healthz`, `/readyz` | Kubernetes | Alive; database reachable |

Tables, made on start if missing: `models`, `runs`, `answers`.

## Privacy

The catalog holds no brief or answer text, only counts, times and costs. The logs hold counts only.
