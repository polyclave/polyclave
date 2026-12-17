# Phase 7.0: Folders, tags and archive

**Release:** v0.2.9 · **Completed:** Dec 17, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 7.0 gives decision records a place to live, with a new look for the council's pages. Records and saved briefs go into folders that nest, are private or shared, and carry tags; folders and records can be archived and restored, and nothing is deleted. Each folder has a tab and a color of its own, and the home page shows the folders as a stack of real folders. A folder also carries rules: which seats may read briefs convened in it, or zero-retention seats only. The council service enforces those rules for every brief and follow-up and keeps a copy in each record, which is what lets the council take confidential work (Phase 7.2, the Tensor pack). The screens follow the mockups approved before development: records in folders, folder settings, and moving and tagging several records at once.

## How a folder's rules reach the seats

```mermaid
flowchart LR
  p["Person at council.&lt;domain&gt;<br/>brief + folder"] --> w["Front end<br/>names the person from the session<br/>(web:&lt;username&gt;)"]
  w --> c["Council service<br/>rules for this person and folder"]
  c --> r{"Allowed seats =<br/>intersection along the path<br/>(+ zero-retention only)"}
  r -->|"allowed"| s["Only those seats<br/>get the brief"]
  r -->|"not allowed"| x["Never sent"]
  s --> k["Clerk"] --> rec["Decision record<br/>with a copy of the rules"]
```

## Who sees what

```mermaid
flowchart TB
  u["Unfiled<br/>every member"]
  sh["Shared folder<br/>every member"]
  pr["Private folder<br/>its owner only"]
  cf["Confidential folder<br/>only its owner files,<br/>moves out, makes folders"]
  pr --> in["Folders inside inherit:<br/>seen only if every folder above is"]
  cf --> in2["Rules inherited,<br/>can only narrow"]
```

## What was built

| Component | Version | Role |
| --- | --- | --- |
| Council service | 0.3.1 (chart `council` 0.3.1) | Tables `council_folders`, `council_drafts`; `council_runs` gains `folder_id`, `tags`, `archived_at`, `rules`; folder, library, bulk-change and draft endpoints; `POST /v1/runs` with a folder convenes only its allowed seats and stores the rules |
| Council front end | 0.2.1 (chart `council-web` 0.2.1) | The Phase 7.0 look, from mockups approved before development: home with the folders as a stack of real folders in their own colors, a quick brief and this month's totals; folder page with its rules, numbers and record cards grouped by month; record page with the verdict as a headline, how each seat leans, and the numbers in tiles; dark brief page with "Filed in" and a ring of the seats that will read it; phone layouts; back button, breadcrumbs and keys on every page; changes in place, no reloads; folder settings with a color |
| CI | `council-image` | A PostgreSQL service for the folder tests |
| About page | chart `hello` 0.5.2 | Release v0.2.9 |
| Scripts | `89` | The exit test |

## Decisions

| Decision | Why | Record |
| --- | --- | --- |
| The folder carries the seat rules, enforced by the council service | Confidential work stays with zero-retention seats however the brief is convened, follow-ups included | [ADR 0021](../../adr/0021-folders.md) |
| Sub-folders can only narrow | A folder inside a confidential folder can never reach more seats than its parent | [ADR 0021](../../adr/0021-folders.md) |
| The person comes from the session, never the page | The browser cannot claim to be someone else or choose the seats | [ADR 0021](../../adr/0021-folders.md) |
| Only the owner changes a folder's settings | One person answers for a folder's rules | [ADR 0021](../../adr/0021-folders.md) |
| Folders as real folders, in color; a back button and keys everywhere | People should enjoy working in it and never hunt for a way back | |
| Archive instead of delete | A decision record is evidence; nothing is lost by mistake | [ADR 0021](../../adr/0021-folders.md) |
| Existing records start in Unfiled | Nothing changes for records made before 7.0 | [ADR 0021](../../adr/0021-folders.md) |

## Evidence

Deployed from branch `feat/phase-7-0-folders`:

```text
==> Components
    ok    council: Synced/Healthy
    ok    council-web: Synced/Healthy
    ok    council service image 0.3.1
    ok    front end image 0.2.1
==> Front end: new pages and API need a session
    ok    /new sends a signed-out visitor to sign in
    ok    /folders/new/settings sends a signed-out visitor to sign in
    ok    /api/library refused without a session (401)
    ok    /api/drafts refused without a session (401)
    ok    changing records refused without a session (401)
==> Folder rules, enforced by the council service (about 30 seconds)
    convening a one-seat council in a test folder ... 00:00
    convening a one-seat council in a test folder ... 00:01
    convening a one-seat council in a test folder ... 00:02
    convening a one-seat council in a test folder ... 00:03
    convening a one-seat council in a test folder ... 00:04
    convening a one-seat council in a test folder ... 00:05
    convening a one-seat council in a test folder ... 00:06
    convening a one-seat council in a test folder ... 00:07
    convening a one-seat council in a test folder ... 00:08
    convening a one-seat council in a test folder ... 00:09
    convening a one-seat council in a test folder ... 00:10
    convening a one-seat council in a test folder ... 00:11
    convening a one-seat council in a test folder ... 00:12
    convening a one-seat council in a test folder ... 00:13
    convening a one-seat council in a test folder ... 00:14
    convening a one-seat council in a test folder ... 00:15
    convening a one-seat council in a test folder ... 00:16
    convening a one-seat council in a test folder ... 00:17
    convening a one-seat council in a test folder ... 00:18
    convening a one-seat council in a test folder ... 00:19
    convening a one-seat council in a test folder ... 00:20
    convening a one-seat council in a test folder ... 00:21
    convening a one-seat council in a test folder ... 00:22
    convening a one-seat council in a test folder ... 00:23
    ok    a sub-folder narrows its parent: one zero-retention seat allowed
    ok    a private folder is invisible to another member
    ok    another member cannot convene the council in it
    ok    the run in that folder convened only the allowed seat
    ok    the record holds only that seat's answer
    ok    the record keeps a copy of the rules that applied
    ok    the record is invisible to another member
    ok    only the owner moves records out of a confidential folder
    ok    moving and tagging a record
    ok    listing by folder and by tag
    ok    archiving a record (it moves to the archive)
    ok    restoring it
    ok    saved briefs belong to their author
    ok    the test record and folders archived (nothing deleted)
    ok    the test run cost $0.0174
  Then, in a browser (only a person can do this):
    1. https://council.polyclave.com : New folder, make it private, tick Zero-retention seats only.
    2. New brief here: the brief page shows which seats will read it; convene the council.
    3. On the records page tick two records, Move or tag, pick a folder, add a tag.
    4. Archive one record, open Archive, restore it.
Phase 7.0 folders exit test: PASS
```

The walk-through: a private folder with zero-retention seats only, a brief convened in it reaching only those seats, two records moved and tagged at once, one archived and restored. Test 86 passed again.

## Cost

One one-seat test run per exit test (about a cent); no new DigitalOcean resources.

## Next

Phase 7.1: scenarios (One model, Draft and check, Focused council, Full council with a cross-examination round), then Phase 7.2: the Tensor pack, run as a Full council in a zero-retention folder.
