# ADR 0021: Folders, tags and archive for decision records

**Status:** accepted · **Date:** 2026-12

## Context
Every council run is kept as a decision record, and until Phase 7.0 every member saw every record in one list. Two needs came together. People want to file records by subject and find them later. And confidential work, the reason the council exists, must reach only seats whose provider keeps nothing, which the general council (all seven seats) cannot promise. The rule has to hold for every brief and every follow-up, so it cannot depend on the person remembering to pick the right council.

## Decision
- **Folders hold the rules.** A folder nests to any depth (up to 10), is private (its owner) or shared (every member), and can name the seats allowed to read briefs convened in it, or require zero-retention seats only. Folders inside inherit their parents' rules and can only narrow them: the seats allowed are the intersection along the path. A confidential folder takes records, moves and new folders only from its owner. Only a folder's owner changes its settings.
- **The council service enforces them.** The front end names the person (`web:<username>`, from the session) and the folder; the service works out the rules, convenes only the allowed seats, refuses folders the person may not use, and keeps a copy of the rules in the record. A follow-up stays in its record's folder. The browser never decides who it is or which seats run.
- **One place per record, many tags.** A record or saved brief sits in exactly one folder, or in Unfiled. Only a record's author moves it from where every member sees it into a private folder, so nobody can hide a colleague's record. Tags (up to 12, free-form) cut across folders.
- **Archive, never delete.** Folders and records can be archived and restored. Nothing is deleted from the front end.
- **Existing records start in Unfiled**, visible to every member as before; the workspace's runs land there too.
- **Saved briefs** (drafts) live in folders and are seen only by their author.
- **Folders look like folders.** Each has a tab and a color its owner picks from a set built on the seat colors; the service stores the color's name, the front end draws it.

## Consequences
The council can now be trusted with confidential material, folder by folder, and the record shows the rules that applied. A private folder is invisible to administrators in the front end too; the database still holds it, and the operator scripts see shared and Unfiled records only. A seat whose `keeps` value changes in `council.yaml` changes what every zero-retention folder allows on its next run. Phase 7.1 (scenarios) and 7.2 (the Tensor pack) build on folders: the pack runs as a Full council in a zero-retention folder.
