# Council service

One brief goes to every council seat at once. Each seat answers from its own role, then the clerk sums up where the seats agree, where they differ, and what to do. Every run is kept as a decision record.

To the workspace (LibreChat) it looks like one OpenAI-compatible model, `council`, on the endpoint **Council**. It reaches models only through the model gateway, with its own gateway key and monthly limit, and accepts requests only with its own key. It has no public address.

| Path | What it is |
| --- | --- |
| `council/app.py` | The service (FastAPI): `/v1/chat/completions` (`council` and `clerk`, for LibreChat), `POST /v1/runs` (a run as a stream of events, for the council front end), `/v1/models`, `/v1/seats`, `GET /v1/runs`, `POST /v1/runs/select`, `/v1/runs/{id}`, `/healthz`, `/readyz` |
| `tests/` | Tests with a fake gateway: `python -m pytest -q tests`. The record tests also need a throwaway PostgreSQL database: set `COUNCIL_TEST_DATABASE_URL` (CI starts one) |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/council:<VERSION>`, built from our mirrored Python image, non-root |
| `VERSION` | The image version. Bump it to publish a new image: CI never overwrites a published version |

The seats, their roles and the clerk's instructions are configuration, not code: `deploy/charts/council/files/council.yaml`. The deployment is `deploy/charts/council`; the decision is [ADR 0017](../../adr/0017-council-service.md).

## How a run works

1. The person's conversation goes to every seat at once. Each seat gets a system message: its role, the rule to answer only from that role, and a length guide.
2. Answers stream back to the workspace as each seat finishes. A seat that fails or times out is shown as "No answer" and the run goes on.
3. The clerk gets the brief and every answer and writes the summary.
4. The clerk also turns the run into data for the record: a one-sentence verdict, each seat's stance and main point, who backs which claim, the steps in order with their risks, and open questions. If that data cannot be read, the record keeps the summary alone.
5. The run is saved in PostgreSQL (`council` database, table `council_runs`): the brief, each seat's answer, model, tokens, cost and time, and the clerk's summary. The answer ends with the record's id.

Limits (in `council.yaml`): tokens per seat and for the clerk, the time a model may take, the longest brief, and how many runs may go at once (more are refused with 429).

## Folders: the library service

Since Phase 7.1 step 1 ([ADR 0022](../../adr/0022-service-boundaries.md)) folders, their rules, where each record sits, tags, the archive and saved briefs belong to the library service ([`apps/library`](../library/)), in its own database. The council keeps only what it convenes and records. What the rules mean is in [ADR 0021](../../adr/0021-folders.md).

- **Before a run** in a folder, the council asks the library for that folder's constraints for this person (`GET /v1/folders/{id}/rules?user=`) and convenes only the seats they allow: the roles named, and with zero-retention only seats with `keeps: nothing`. A folder the person may not use is refused with the library's answer (404 or 403). If the library cannot be reached, briefs in folders are refused (503); briefs to Unfiled run under the default rules.
- **After a run**, the council files the record in the library (folder, tags, owner, cost, verdict) and marks it filed (`placed`). A background pass every five minutes files any record that was missed. Filing twice changes nothing.
- **Lists**: the front end asks the library which records to show, then `POST /v1/runs/select` with those ids (and any search text) for their summaries. `GET /v1/runs/{id}` does not check who may see a record: the front end asks the library first.
- **Settings:** `LIBRARY_URL` (default `http://library.library.svc:8000`) and `LIBRARY_API_KEY` (in `council-env`).

| Endpoint | What it does |
| --- | --- |
| `GET /v1/seats` | The seats: role, model, color, what the provider keeps |
| `POST /v1/runs/select` | `{ids, q, limit, offset}`: summaries of those records, newest first, searching brief and verdict; each says its `scenario`, how many `points` it has, the person's `calls` so far (counts of accepted, edited, rejected), `open_calls` and whether the `final` decision is written (Phase 7.2: counts only, no text) |

The record keeps a copy of the rules that applied (`rules`). Phase 7.0's tables (`council_folders`, `council_drafts`) and columns (`folder_id`, `tags`, `archived_at`) stay in the database unused after `scripts/do/66-move-folders-to-library.sh` copies them to the library; a later release drops them.

## Estimates and the budget: the catalog service

Since Phase 7.1 step 2 the catalog service ([`apps/catalog`](../catalog/)) owns the models' prices, typical answers, estimates and the month's budget.

- **Before a run** (front end and workspace alike) the council asks the catalog for an estimate of the seats that would answer and refuses the run if its typical cost is more than is left this month (HTTP 402). If the catalog cannot be reached the run goes ahead: the gateway's monthly limit still stops spending.
- **After a run** it reports the run's cost and each answer's model, tokens and seconds (never text) and marks the run reported (`reported`). The background pass every five minutes reports any run missed; on the first start of 0.5.0 it reports every earlier run, so the catalog learns typical answers and this month's spend from them.
- **Settings:** `CATALOG_URL` (default `http://catalog.catalog.svc:8000`) and `CATALOG_API_KEY` (in `council-env`).

| Endpoint | What it does |
| --- | --- |
| `POST /v1/estimate` | `{brief_chars, folder_id, user, seats?, clerk?}`: the catalog's estimate for the seats a brief in that folder would reach, or for the seats and models picked; with `folder` (its path, roles allowed, zero-retention) |

## Seats and models picked on the brief page

Since Phase 7.1 step 3a `POST /v1/runs` takes `seats: [{role, model}]` and `clerk: {model}`. Without them the folder's default seats and the models in `council.yaml` answer, as before (the workspace always works this way).

- **Roles** must be the council's, each once, and allowed by the folder's rules (403 otherwise).
- **Models** must be ones the catalog lists (400 otherwise). In a zero-retention folder every picked model and the clerk's must keep nothing, by the catalog's data terms (403).
- **Budget:** a pick whose typical cost is more than is left this month is refused (402).
- **If the catalog cannot be reached,** a pick of the default models still runs; any other model is refused (503), because it cannot be checked.
- **The record** keeps the models in `rules.models` (role to model), `rules.clerk_model` and `rules.chosen`; each seat's answer names its model and what its provider keeps. A follow-up on the brief page starts with the same seats and models.

`council.yaml` gains `job` per seat: its work in a few words, shown on the brief page.

## Scenarios, scored points and the person's call

Since Phase 7.1 step 3b ([ADR 0023](../../adr/0023-scenarios-and-calls.md)) `POST /v1/runs` takes `scenario`: `one`, `draft`, `focused` or `full` (none: the whole council, as before; the workspace always works that way).

| Scenario | Seats | How they work |
| --- | --- | --- |
| `one` | `Answers` | one seat answers on its own (`scenarios.answer` in `council.yaml`) |
| `draft` | `Drafts`, then `Checks` | the check starts after the draft and reads it (`scenarios.draft`, `scenarios.check`) |
| `focused` | the council roles picked | at once |
| `full` | every role the folder allows | at once, then round 2: each seat reads the others and challenges one claim (`scenarios.cross`); its answers come as `seat` events with `round: 2`, after a `round` event |

In every scenario the clerk sums up and the record's data gains `points`: the text, who backs it, `scores` (evidence, feasibility, cost to act; 1 to 5, 5 is cheapest to act) and the `challenge` it met. The record keeps `scenario`, `rounds` (round 2's answers), `calls` and `final`, and `rules.estimate` (what the catalog expected).

| Endpoint | What it does |
| --- | --- |
| `PUT /v1/runs/{id}/calls/{n}` | `{user, state: accepted|rejected|edited|open, wording}`: the call on point n; only the person who convened the record (403 otherwise) |
| `POST /v1/runs/{id}/final` | `{user}`: the final decision from the calls (409 while a point is open), written without a model |

`GET /v1/seats` also gives the answer limits (`limits.seat_max_tokens`, `limits.clerk_max_tokens`).

## Privacy

Prompt and answer text never reaches the logs: only run ids, counts, costs and timings. The decision record is the one place a run is kept, in the platform's own database on the private network. Which seats may see confidential material is decided per provider in [k8or-platform ADR 0016](https://github.com/k8or/k8or-platform/blob/main/adr/0016-provider-data-terms.md).
