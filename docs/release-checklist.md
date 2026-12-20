# Release checklist

Every phase passes this before it is merged and tagged. The point is to prove that someone who has only the repo and the docs gets a working result.

## On the branch

- [ ] Deployed from the branch, not from `main` (in each repository the phase changes), and the phase's exit test passes.
- [ ] Every fix found during the test is committed on the same branch.
- [ ] Nothing was changed by hand in the cloud console. If something was, it is now in code, or the steps are in the docs.
- [ ] Every new version is pinned: Polyclave's charts in `deploy/apps/values.yaml`, its images in `mirror/images.txt` and each app's `VERSION`; the platform's in k8or-platform (`versions.lock`, `platform/apps/values.yaml`).
- [ ] No keys, passwords, account IDs or confidential pack content in the diff.
- [ ] Every new script states READ-ONLY or CHANGES on its first comment line, and asks before changing anything.

## Fresh-clone test

Done in a new folder (or a new machine), with nothing from the working copy:

- [ ] `git clone` the branch into an empty folder.
- [ ] Follow the guide for this phase word for word, without using anything you know that the guide does not say.
- [ ] Every command in the guide runs as written. Anything you had to add, fix or guess is fixed in the guide.
- [ ] The only inputs needed were your own accounts, keys and names.
- [ ] The exit test passes.

## The pull request

- [ ] Every section of the template is filled in, with the real exit-test output pasted in.
- [ ] Docs updated: the deploy guide, the app READMEs, and the README status table.
- [ ] Phase write-up in `docs/phases/`: what was built and why, diagrams, resources, decisions, problems met and how they were fixed, exit-test evidence, monthly cost.
- [ ] Run logs kept: `~/.polyclave/logs/` holds the output of every script run; paste the exit-test log into the pull request.
- [ ] The lint checks are green.
- [ ] `CHANGELOG.md` has the release's entry (Added, Changed, links to the write-up and ADRs).
- [ ] Merged, `main` pulled, and the release tagged (`v0.2.x`) with notes copied from the pull request.
