# Council service

One brief goes to every council seat at once. Each seat answers from its own role, then the clerk sums up where the seats agree, where they differ, and what to do. Every run is kept as a decision record.

To the workspace (LibreChat) it looks like one OpenAI-compatible model, `council`, on the endpoint **Council**. It reaches models only through the model gateway, with its own gateway key and monthly limit, and accepts requests only with its own key. It has no public address.

| Path | What it is |
| --- | --- |
| `council/app.py` | The service (FastAPI): `/v1/chat/completions` (`council` and `clerk`, for LibreChat), `POST /v1/runs` (a run as a stream of events, for the council front end), `/v1/models`, `GET /v1/runs`, `/v1/runs/{id}`, `/healthz`, `/readyz` |
| `council/library.py` | Folders, tags, archive and saved briefs (Phase 7.0): the rules, and their tables |
| `tests/` | Tests with a fake gateway: `python -m pytest -q tests`. The folder tests also need a throwaway PostgreSQL database: set `COUNCIL_TEST_DATABASE_URL` (CI starts one) |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/council:<VERSION>`, built from our mirrored Python image, non-root |
| `VERSION` | The image version. Bump it to publish a new image: CI never overwrites a published version |

The seats, their roles and the clerk's instructions are configuration, not code: `platform/charts/council/files/council.yaml`. The deployment is `platform/charts/council`; the decision is [ADR 0017](../../adr/0017-council-service.md).

## How a run works

1. The person's conversation goes to every seat at once. Each seat gets a system message: its role, the rule to answer only from that role, and a length guide.
2. Answers stream back to the workspace as each seat finishes. A seat that fails or times out is shown as "No answer" and the run goes on.
3. The clerk gets the brief and every answer and writes the summary.
4. The clerk also turns the run into data for the record: a one-sentence verdict, each seat's stance and main point, who backs which claim, the steps in order with their risks, and open questions. If that data cannot be read, the record keeps the summary alone.
5. The run is saved in PostgreSQL (`council` database, table `council_runs`): the brief, each seat's answer, model, tokens, cost and time, and the clerk's summary. The answer ends with the record's id.

Limits (in `council.yaml`): tokens per seat and for the clerk, the time a model may take, the longest brief, and how many runs may go at once (more are refused with 429).

## Folders, tags and archive

Phase 7.0; the decision is [ADR 0021](../../adr/0021-folders.md). Callers holding the council key say who the person is with `?user=` (the front end sets `web:<username>` from the signed-in session; the browser never chooses it). Without it, only shared folders and Unfiled records are visible.

- **Folders** nest up to 10 deep. A folder is **private** (its owner only) or **shared** (every member); a folder inside a private one is seen only by those who see every folder above it. Records without a folder are **Unfiled** and visible to every member, as before 7.0, and LibreChat's runs land there.
- **Seat rules.** A folder can name the seats allowed to read briefs convened in it, and can require **zero-retention seats only** (seats whose provider keeps nothing, `keeps: nothing` in `council.yaml`). Folders inside inherit the rules and can only narrow them: the seats allowed are the intersection along the path. `POST /v1/runs` with `folder_id` convenes only those seats, follow-ups included, and the record keeps a copy of the rules that applied (`rules`).
- **Confidential.** In a confidential folder, and below it, only the folder's owner files records, moves them out or creates folders. Only a folder's owner changes its settings, confidential or not.
- **Moving records:** any member who sees a record can move it, except that only its author moves it from where everyone sees it into a private folder, and only a confidential folder's owner moves records out of it.
- **Tags:** up to 12 free-form tags per record, to filter by.
- **Archive:** folders and records can be archived and restored. Nothing is deleted. Archiving a folder hides everything inside it.
- **Saved briefs (drafts):** a brief not yet convened, kept in a folder, seen only by its author.

| Endpoint | What it does |
| --- | --- |
| `GET /v1/library` | The folders the person can see, with their color, rules, counts, this month's runs and cost and latest verdict; the tags; the seats; this month's totals |
| `POST /v1/folders`, `PATCH /v1/folders/{id}` | Create a folder; change its name, place, visibility, seats, zero-retention, confidential, `archived` |
| `GET /v1/folders/{id}/rules` | The seats a brief convened there may reach (`unfiled` for Unfiled) |
| `GET /v1/runs?folder=&tag=&q=&limit=&offset=` | Records: `all`, `unfiled`, `archive` or a folder id (with its sub-folders); by tag; searching brief and verdict |
| `PATCH /v1/runs` | Several records at once: `folder_id` (move; `null` for Unfiled), `add_tags`, `remove_tags`, `archived` |
| `GET/POST /v1/drafts`, `DELETE /v1/drafts/{id}` | Saved briefs |

Tables, made on start if missing: `council_folders`, `council_drafts`, and new columns on `council_runs` (`folder_id`, `tags`, `archived_at`, `rules`). Existing records start in Unfiled.

## Privacy

Prompt and answer text never reaches the logs: only run ids, counts, costs and timings. The decision record is the one place a run is kept, in the platform's own database on the private network. Which seats may see confidential material is decided per provider in [ADR 0016](../../adr/0016-provider-data-terms.md).
