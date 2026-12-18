# ADR 0023: Scenarios, scored points and the person's call

**Status:** accepted · **Date:** 2026-12

## Context
Until Phase 7.1 every brief went to the whole council at once, and the record ended with the clerk's summary. People asked for lighter ways to work (one model for a quick question, a draft checked by a second model) and a heavier one for decisions that matter (the seats challenging each other). And a record is advice: the decision is the person's, so the record should say which points they took, changed or turned down.

## Decision
- **Four scenarios**, picked on the brief page, run by the council service ([ADR 0022](0022-service-boundaries.md)):
  - **One model:** one seat (Answers) answers on its own.
  - **Draft and check:** one seat drafts (Drafts); a second (Checks) reads the draft and lists what is wrong. The check starts after the draft.
  - **Focused council:** the seats chosen answer at once.
  - **Full council:** every seat the folder allows, then round 2: each seat reads the others' answers and challenges one claim, ruling it valid, partly valid or wrong.
  The prompts are in `council.yaml` (`scenarios`). The workspace always convenes the whole council, as before.
- **The clerk sums up and scores** in every scenario: 3 to 6 points, each with who backs it, scores from 1 to 5 for evidence, feasibility and cost to act (5 is cheapest), and the challenge it met, from round 2 or the check.
- **The person's call:** on the record, the person who convened it accepts, rejects or edits each point; nobody else can. The calls are kept with the record in the council's database; the council's answers never change.
- **The final decision** is written from the calls, without a model: the accepted and edited points, in the person's words, and what was rejected. It can be written again after changing a call.
- **Folder rules still hold.** One model and Draft and check have their own seats, not council roles, so a folder's roles do not limit them; its zero-retention rule does (each model must keep nothing). A full council needs every seat the folder allows.
- **Saved councils:** a scenario, its seats and models and the clerk's model can be saved under a name, kept by the library service, private to the person (up to 20). One can be the default: every new brief starts with it. The models are checked when a brief is convened, not when it is saved, so a saved council that names a model since removed is refused then, with the reason.
- **Estimates know the scenarios** (the catalog): the check reads the draft and starts after it; round 2 reads every answer and comes after round 1.

## Consequences
A record now says how the council worked, how it argued, and what the person decided, which is what a decision record is for. A full council costs about twice a focused one and takes longer; the brief page shows each scenario's price and time before convening. Records from before Phase 7.1 have no scenario and no points; they show as before.
