# Library service

Folders and their rules, where each decision record sits, tags, the archive and saved briefs, in the library's own database (`library`). Phase 7.1 step 1 moved this out of the council service ([ADR 0022](../../adr/0022-service-boundaries.md)); what the rules mean is in [ADR 0021](../../adr/0021-folders.md).

It has no public address. Only the council service and the council front end call it, at `library.library.svc:8000`, with the key in `LIBRARY_API_KEY`; any other key is refused. Callers say who the person is with `?user=` (the front end sets `web:<username>` from the signed-in session; the browser never chooses it). Without it, only shared folders and Unfiled records are visible.

| Path | What it is |
| --- | --- |
| `library/rules.py` | The rules, with no database: who sees a folder, who files in it, the constraints along a path, names, tags, colors |
| `library/app.py` | The service (FastAPI) and its tables |
| `tests/` | `python -m pytest -q tests`. The API tests need a throwaway PostgreSQL database: set `LIBRARY_TEST_DATABASE_URL` (CI starts one) |
| `requirements.in` / `requirements.txt` | Direct dependencies / every package pinned with its hash |
| `Dockerfile` | Image `ghcr.io/polyclave/library:<VERSION>`, built from our mirrored Python image, non-root |
| `VERSION` | The image version. Bump it to publish a new image: CI never overwrites a published version |

The deployment is `platform/charts/library`; its secret `library-env` (key and database address) is written by `scripts/do/61-write-secrets.sh`.

## The rules

- **Folders** nest up to 10 deep. A folder is **private** (its owner only) or **shared** (every member); a folder inside a private one is seen only by those who see every folder above it. Records without a folder are **Unfiled** and visible to every member.
- **Constraints.** A folder can name the roles allowed to read briefs convened in it, and can require **zero-retention seats only**. Folders inside inherit them and can only narrow them: the roles allowed are the intersection along the path. The library works out the constraints; the council service applies them to its seats.
- **Confidential.** In a confidential folder, and below it, only the folder's owner files records, moves them out or creates folders. Only a folder's owner changes its settings.
- **Moving records:** any member who sees a record can move it, except that only its author moves it from where everyone sees it into a private folder, and only a confidential folder's owner moves records out of it.
- **Tags:** up to 12 free-form tags per record.
- **Archive:** folders and records can be archived and restored. Nothing is deleted.
- **Saved briefs:** a brief not yet convened, kept in a folder, seen only by its author.
- **Look:** each person's density and theme, read and changed only for that person.
- **Safe by default:** a record the library has not been told about is shown nowhere.

## Endpoints

| Endpoint | Caller | What it does |
| --- | --- | --- |
| `GET /v1/library` | front end | The folders the person can see, with color, constraints, counts, this month's runs and cost and latest verdict; Unfiled, all and archived counts; tags; colors; `yours` (the records the person convened and the folders they own, for the account menu) |
| `POST /v1/folders`, `PATCH /v1/folders/{id}` | front end | Create a folder; change its name, place, color, visibility, seats, zero-retention, confidential, `archived` |
| `GET /v1/folders/{id}/rules` | council | The constraints for convening there (`unfiled` for Unfiled); 404 or 403 if the person may not |
| `GET /v1/selection?folder=&tag=` | front end | The record ids a list shows: `all`, `unfiled`, `archive` or a folder id (with its sub-folders) |
| `POST /v1/placements/lookup`, `GET /v1/placements/{id}` | front end | Where records sit, for those the person may see (404 otherwise) |
| `PATCH /v1/placements` | front end | Several records at once: `folder_id` (move; `null` for Unfiled), `add_tags`, `remove_tags`, `archived` |
| `POST /v1/placements` | council | File new records (one or a list); a record already filed keeps its place |
| `GET/POST /v1/drafts`, `DELETE /v1/drafts/{id}` | front end | Saved briefs |
| `GET/POST /v1/councils`, `PATCH/DELETE /v1/councils/{id}` | front end | Saved councils (Phase 7.1): a name, a scenario, its seats and models, the clerk's model; private to the person, up to 20, names unique per person; `default: true` makes one the default (only one at a time) |
| `GET/PUT /v1/preferences` | front end | The person's look (Phase 7.2): `density` (`compact`, the default, or `comfortable`) and `theme` (`light`, the default, `dark`, or `system` to follow the device); `saved` is false until they first choose. A key left out keeps its value |
| `POST /v1/import` | `66-move-folders-to-library.sh` | The one-time move of Phase 7.0's data from the council database; keeps ids; safe to run again |
| `/healthz`, `/readyz` | Kubernetes | Alive; database reachable |

Tables, made on start if missing: `folders`, `placements`, `drafts`, `councils`, `preferences`.

## Privacy

Folder names, briefs and tags never reach the logs: only ids and counts.
