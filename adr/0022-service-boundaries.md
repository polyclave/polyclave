# ADR 0022: Service boundaries: each piece of business logic in its own service and database

**Status:** accepted · **Date:** 2026-12

## Context
By Phase 7.0 the council service did two different jobs: it convened the council (seats, clerk, decision records) and it kept the library (folders, their rules, tags, the archive, saved briefs), all in one database. Phase 7.1 adds more business logic: which models a person may pick, what each costs and how long it takes, and whether a council fits a budget. Putting that into the same service would make one large service whose parts change for different reasons and cannot be tested, deployed or reasoned about on their own. The front end, too, should show things, not decide them.

## Decision
- **The front end has no business rules.** `council-web` shows pages, holds the session and passes requests on (a backend for the front end). It names the person from the session; it never decides who may see what, which seats run or what anything costs.
- **One service per kind of business logic, each with its own database.** Each service owns its tables and nothing else reads or writes them. A service reaches another's data only through that service's API.

| Service | Owns | Database |
| --- | --- | --- |
| `council-web` | pages, session, the backend for the front end | none |
| `council` | runs, seats, rounds, the clerk, scoring, decision records | `council` |
| `library` | folders and their rules, where each record sits, tags, the archive, saved briefs | `library` |
| `catalog` (Phase 7.1) | models, prices, what each provider keeps, typical lengths and times, estimates, budgets | `catalog` |
| `gateway` | every call to a model provider, app keys, spend | `litellm` |

- **Internal only, a key per service.** Services are reached inside the cluster (`<name>.<name>.svc:8000`), never from the internet. Each takes only its own key (`LIBRARY_API_KEY`, `COUNCIL_API_KEY` and so on); a key for one service is refused by another. Each has its own database user, granted rights on its own database only.
- **Rules are decided where the data lives, enforced where the action happens.** The library works out a folder's constraints (which roles, zero-retention, confidential) for a person; the council applies them to its seats before any brief is sent. Neither trusts the browser.
- **Safe by default between services.** A list shows only records the library has placed, so a record the library does not know yet is shown nowhere rather than everywhere. If the library cannot be reached, briefs in folders are refused (503) instead of running without their rules; Unfiled briefs still run under the default rules.
- **Records are filed once, reliably.** After saving a record the council files it in the library and marks it filed; a background pass files any record missed (for example while the library was restarting). Filing twice changes nothing.
- **Moving data between services is a script with a check.** Phase 7.0's folders moved from the council database to the library by `scripts/do/66-move-folders-to-library.sh`, which keeps ids and can be run again safely. The old tables stay in the council database, unused, until a later release drops them.

## Consequences
Each service can be changed, tested and released on its own, with its own image and version, and the database of one cannot be damaged by another. A list of records now takes three calls (library selection, council summaries, library places) instead of one query; at our scale that costs milliseconds. Every new service adds a database, a user, a secret, a chart and a workflow, all following the same pattern (`platform/charts/library` is the template). The architecture page ([`docs/architecture.md`](../docs/architecture.md)) shows the services and how they call each other.
