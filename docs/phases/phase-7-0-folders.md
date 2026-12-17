# Phase 7.0: Folders, tags and archive

**Release:** v0.2.9 · **Completed:** Dec 17, 2026 · **Status:** lab-tested · **Author:** Raj Mars Marni

Phase 7.0 gives decision records a place to live. Records and saved briefs go into folders that nest, are private or shared, and carry tags; folders and records can be archived and restored, and nothing is deleted. A folder also carries rules: which seats may read briefs convened in it, or zero-retention seats only. The council service enforces those rules for every brief and follow-up and keeps a copy in each record, which is what lets the council take confidential work (Phase 7.2, the Tensor pack). The screens follow the mockups approved before development: records in folders, folder settings, and moving and tagging several records at once.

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
| Council service | 0.3.0 (chart `council` 0.3.0) | Tables `council_folders`, `council_drafts`; `council_runs` gains `folder_id`, `tags`, `archived_at`, `rules`; folder, library, bulk-change and draft endpoints; `POST /v1/runs` with a folder convenes only its allowed seats and stores the rules |
| Council front end | 0.2.0 (chart `council-web` 0.2.0) | Records page with the folder tree, tags and archive, grouped by month; brief page with the folder picker and the seats that will read the brief, tags and saved briefs; folder settings page; the move-and-tag dialog; record page with folder, tags, move and archive |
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
| Archive instead of delete | A decision record is evidence; nothing is lost by mistake | [ADR 0021](../../adr/0021-folders.md) |
| Existing records start in Unfiled | Nothing changes for records made before 7.0 | [ADR 0021](../../adr/0021-folders.md) |

## Evidence

Deployed from branch `feat/phase-7-0-folders`:

```text
<!-- EVIDENCE:89 -->
```

The walk-through: a private folder with zero-retention seats only, a brief convened in it reaching only those seats, two records moved and tagged at once, one archived and restored. Test 86 passed again.

## Cost

One one-seat test run per exit test (about a cent); no new DigitalOcean resources.

## Next

Phase 7.1: scenarios (One model, Draft and check, Focused council, Full council with a cross-examination round), then Phase 7.2: the Tensor pack, run as a Full council in a zero-retention folder.
