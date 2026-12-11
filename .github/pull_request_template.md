## What this changes

<!-- One or two sentences: what is different after this merges, and why. -->

## Phase and release

<!-- For example: v0.2 Phase 1, will be tagged v0.2.0. Or: maintenance, no tag. -->

## How it was tested

Deployed from this branch: yes / no (explain)

<!-- Where it ran (DigitalOcean region, cluster name), which scripts, in what order. -->

### Exit test output

```text
<!-- Paste the real output of the exit test, for example scripts/do/30-verify-cluster.sh. Remove any keys. -->
```

### Fresh-clone test

<!-- Did you follow the guide from a new clone? What, if anything, had to be fixed in the docs? -->

## Docs updated

- [ ] Guide for this phase
- [ ] READMEs of the scripts, stacks or modules touched
- [ ] README status table
- [ ] `versions.lock` for any new or changed version

## Changes to cloud resources

<!-- Paste the "Plan: X to add, Y to change, Z to destroy" line and list anything destroyed or replaced. Write "none" if this changes no infrastructure. -->

## How to roll back

<!-- The exact steps to undo this, for example: deploy main again with 20-plan-cluster.sh and 21-apply-cluster.sh. -->

## Checklist

- [ ] [Release checklist](https://github.com/polyclave/polyclave/blob/main/docs/release-checklist.md) done
- [ ] No secrets, account IDs or confidential pack content in the diff
- [ ] Lint checks green
