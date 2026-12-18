# Phase 7.1: Service boundaries, model choice and scenarios

**Release:** v0.2.10 · **Completed:** Dec 18, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 7.1 does two things. First, it draws the service boundaries: each kind of business logic lives in a service of its own, with its own database and key, and the front end holds no business rules ([ADR 0022](../../adr/0022-service-boundaries.md)). Folders moved out of the council into a new **library** service, and a new **catalog** service knows the models, their prices and what each provider keeps, learns how long answers typically are and take, estimates a council before it is convened and keeps the month's budget. Second, on that footing, the person gets real choices on the brief page: how the council works (four **scenarios**), which seats answer and which **model** sits in each, the **estimate** and what is left of the budget before convening, and on the record their **call** on every scored point and the **final decision** ([ADR 0023](../../adr/0023-scenarios-and-calls.md)). Saved councils and an account menu round it off. The screens follow the mockups approved before development.

## The services after Phase 7.1

```mermaid
flowchart LR
  person["Person<br/>browser"] -->|HTTPS| web["council-web<br/>pages, session,<br/>no business rules"]
  web --> lib["library<br/>folders, rules, places,<br/>saved briefs and councils"]
  web --> council["council<br/>scenarios, rounds, records,<br/>scores, calls, final decision"]
  web --> cat["catalog<br/>models, prices, typical answers,<br/>estimates, budget"]
  council -->|"folder rules,<br/>file each record"| lib
  council -->|"estimate before a run,<br/>report cost after"| cat
  council --> gw["model gateway"]
  cat -->|"the model list"| gw
  lib --- dl[("library DB")]
  council --- dc[("council DB")]
  cat --- dk[("catalog DB")]
```

## A full council, from the brief to the decision

```mermaid
sequenceDiagram
  participant P as Person
  participant C as council
  participant K as catalog
  P->>C: brief, folder, Full council, a model per seat
  C->>K: estimate (both rounds), allowed here? fits the budget?
  C->>C: round 1: every seat answers at once
  C->>C: round 2: each seat challenges one claim
  C->>C: the clerk sums up and scores each point
  P->>C: accept, reject or edit each point
  P->>C: write the final decision (no model)
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Library service | 0.3.0 (new; chart `library` 0.3.0) | Folders and their rules, where each record sits, tags, the archive, saved briefs, saved councils; its own database `library`; script 66 moved Phase 7.0's folders into it, ids kept |
| Catalog service | 0.3.0 (new; chart `catalog` 0.3.0) | Models, prices, makers and data terms read from the gateway; typical answers from the council's reports; estimates by scenario; the council's monthly budget; its own database `catalog` and its own gateway key |
| Council service | 0.7.0 (chart `council` 0.7.0) | Folder rules from the library, prices and budget from the catalog; seats and models picked per brief, checked again; four scenarios with round 2; points scored by the clerk; the person's calls and the final decision; reports each run to the catalog; text-free operator list |
| Council front end | 0.5.0 (chart `council-web` 0.5.0) | Scenario cards with price and time; who answers, with a model picker; the estimate and the budget; record with the steps, scored points, calls and final decision; saved councils; the account menu; the keyboard shortcuts |
| Model gateway | chart `models` 0.1.1 | Each model's maker and data terms for the catalog; the catalog's key ($1 a month, reads the model list) |
| Infrastructure | OpenTofu, scripts 61 and 63 | Databases and users `library` and `catalog`; their secrets and grants |
| CI | `library-image`, `catalog-image` | Tests against PostgreSQL, images published once per version |
| About page | chart `hello` 0.5.3 | Release v0.2.10 |
| Scripts | `66`, `91`, `92`; `89` updated | The move to the library; the catalog test; the scenarios test; folders through the library |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| Each kind of business logic in its own service and database; the front end only shows | Clear boundaries: each part changes, is tested and released on its own, and one cannot damage another's data | [ADR 0022](../../adr/0022-service-boundaries.md) |
| Rules decided where the data lives, enforced where the action happens | The library works out a folder's rules and the catalog what a model keeps; the council applies both before any brief is sent | [ADR 0022](../../adr/0022-service-boundaries.md) |
| A record the library does not know is shown nowhere | Safe by default between services | [ADR 0022](../../adr/0022-service-boundaries.md) |
| Models and prices stay in the models chart; the catalog reads them from the gateway | One place for each setting | [ADR 0022](../../adr/0022-service-boundaries.md) |
| The budget check stops a run before it starts; the gateway's limit stays the hard stop | A person sees "not enough budget left" before spending, not after | [ADR 0022](../../adr/0022-service-boundaries.md) |
| Four scenarios; Draft and check in turn; round 2 for a full council | Light work stays cheap and quick; decisions that matter get the seats to test each other | [ADR 0023](../../adr/0023-scenarios-and-calls.md) |
| The person who convened a record makes the calls; the final decision is written from them without a model | The decision is the person's, in their words, and costs nothing to write | [ADR 0023](../../adr/0023-scenarios-and-calls.md) |
| Saved councils private to each person, with one default | A team member's usual setup is one click away and never imposed on anyone else | [ADR 0023](../../adr/0023-scenarios-and-calls.md) |

## Evidence

Deployed from branch `feat/phase-7-1-scenarios`, step by step (library, catalog, model choice, scenarios, saved councils), each step with its runbook and logs in the private operations repository.

The scenarios (`92-verify-scenarios.sh`):

```text
==> Components
    ok    council: Synced/Healthy
    ok    council image 0.7.0
    ok    council-web: Synced/Healthy
    ok    council-web image 0.5.0
    ok    catalog: Synced/Healthy
    ok    catalog image 0.3.0
    ok    library: Synced/Healthy
    ok    library image 0.3.0
This will CHANGE the council's records: three short runs (one model, draft and check, a full
council with round 2) as a test identity, about $0.05 in all, kept as Unfiled records.
==> Three scenarios, asked from the front end's pod (about 2 minutes)
    convening three test councils ... 02:46
    ok    one model: one seat answered (on deepseek-v4-pro)
    ok    draft and check: the draft, then the check that read it
    ok    full council: round 2 followed, 7 challenge(s)
    ok    the record keeps both rounds and 5 scored point(s) (full council cost $0.1933)
    ok    only the person who convened it makes the calls on its points
    ok    the final decision waits for a call on every point
    ok    the final decision keeps the edited wording
Scenarios exit test: PASS
```

The catalog (`91-verify-catalog.sh`):

```text
==> Components
    ok    catalog: Synced/Healthy
    ok    catalog image 0.3.0
    ok    council: Synced/Healthy
    ok    council image 0.7.0
    ok    council-web: Synced/Healthy
    ok    council-web image 0.5.0
==> Front end: the new API needs a session
    ok    /api/models refused without a session (401)
    ok    /api/budget refused without a session (401)
    ok    /api/estimate refused without a session (401)
==> The catalog, asked from the front end's pod (up to 2 minutes)
    ok    the catalog refuses the council's key (each service has its own)
    ok    the catalog read 8 models from the gateway (if 0 or an error: run 82-gateway-keys.sh, the catalog's gateway key is new)
    ok    makers, prices and data terms match platform/charts/models/values.yaml
    ok    the budget is the council's limit; spent this month $3.3053
    ok    typical answers known for 8 model(s), from the council's reports
    ok    an estimate for a 2,000-character brief: about $0.141384, at most $0.44576, about 46.0 s
    ok    it fits what is left of the month's budget
    ok    a pick from the brief page: two seats on deepseek-v4-pro cost less than the whole council
    ok    a model the catalog does not know is refused (400)
Catalog exit test: PASS
```

Folders through the library, saved councils (`89-verify-folders.sh`):

```text
==> Components
    ok    library: Synced/Healthy
    ok    council: Synced/Healthy
    ok    council-web: Synced/Healthy
    ok    library service image 0.3.0
    ok    council service image 0.7.0
    ok    front end image 0.5.0
==> Front end: new pages and API need a session
    ok    /new sends a signed-out visitor to sign in
    ok    /folders/new/settings sends a signed-out visitor to sign in
    ok    /api/library refused without a session (401)
    ok    /api/drafts refused without a session (401)
    ok    changing records refused without a session (401)
==> Folder rules from the library, enforced by the council service (about 30 seconds)
    convening a one-seat council in a test folder ... 00:19
    ok    the council service no longer answers folder requests
    ok    the library refuses the council's key (each service has its own)
    ok    a sub-folder narrows its parent: one zero-retention seat allowed
    ok    a private folder is invisible to another member
    ok    another member cannot convene the council in it
    ok    the run in that folder convened only the allowed seat
    ok    the record holds only that seat's answer
    ok    the record keeps a copy of the rules that applied
    ok    the council filed the record in the library, in that folder with its tag
    ok    the record is invisible to another member
    ok    only the owner moves records out of a confidential folder
    ok    moving and tagging a record
    ok    listing by folder and by tag
    ok    archiving a record (it moves to the archive)
    ok    restoring it
    ok    the council gives the summaries for the library's list
    ok    saved councils belong to the person who saved them
    ok    saved briefs belong to their author
    ok    the test record and folders archived (nothing deleted)
    ok    the test run cost $0.0219
  Then, in a browser (only a person can do this):
    1. https://council.polyclave.com : New folder, make it private, tick Zero-retention seats only.
    2. New brief here: the brief page shows which seats will read it; convene the council.
    3. On the records page tick two records, Move or tag, pick a folder, add a tag.
    4. Archive one record, open Archive, restore it.
Folders exit test (library service): PASS
```

The walk-throughs: a brief with picked models in a zero-retention folder; over-budget refused before convening; a full council with round 2, the calls and the final decision; saved councils and the default council; the account menu. Test 86 passed after every step.

## Problems met and fixed on this branch

| Problem | Fix |
| --- | --- |
| The first push of a new image to GitHub's registry was refused once | The runbooks try a failed workflow once more on their own |
| The council pod started before its new catalog key reached its secret | A runbook step checks each pod for its key and restarts only one that lacks it |
| The runner hid a line that looked like a secret, so a check failed | Check lines never look like a secret |
| An OpenTofu note about drift was read as a planned change | Only lines that say what the plan will do are counted |
| Closing a dialog with Esc also left the page | Esc closes the dialog or the menu only |

## Cost

Two small databases in the existing PostgreSQL cluster (no new charges); the catalog's gateway key calls no model. The exit tests cost a few cents (test 92 runs three short councils).

## Next

Phase 7.2: the Tensor pack, run as a Full council in a zero-retention folder.
