# Council service

One brief goes to every council seat at once. Each seat answers from its own role, then the clerk sums up where the seats agree, where they differ, and what to do. Every run is kept as a decision record.

To the workspace (LibreChat) it looks like one OpenAI-compatible model, `council`, on the endpoint **Council**. It reaches models only through the model gateway, with its own gateway key and monthly limit, and accepts requests only with its own key. It has no public address.

| Path | What it is |
| --- | --- |
| `council/app.py` | The service (FastAPI): `/v1/chat/completions` (`council` and `clerk`, for LibreChat), `POST /v1/runs` (a run as a stream of events, for the council front end), `/v1/models`, `GET /v1/runs`, `/v1/runs/{id}`, `/healthz`, `/readyz` |
| `tests/` | Tests with a fake gateway: `python -m pytest -q tests` |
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

## Privacy

Prompt and answer text never reaches the logs: only run ids, counts, costs and timings. The decision record is the one place a run is kept, in the platform's own database on the private network. Which seats may see confidential material is decided per provider in [ADR 0016](../../adr/0016-provider-data-terms.md).
