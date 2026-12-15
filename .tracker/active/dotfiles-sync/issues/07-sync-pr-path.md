# 07: `dotfiles-sync`: PR path

Status: ready-for-agent

Blocked by: 05

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 31-35).

**What to build:** when CI must check a change, Sync lands it through a draft PR. The owner merges, and running the skill again finishes the job.

- [ ] A PR is suggested, with its reason, for changes to CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or anything only Linux CI can check
- [ ] `pr` and `local` override the suggestion
- [ ] The skill pushes the working branch, opens a draft PR and stops
- [ ] It never marks a PR ready or merges one
- [ ] The next run detects the merge from the PR's state and continues: fast-forward, reset, delete the remote branch and, after private, repoint public and continue with public
- [ ] Checked by a real PR round recorded under Comments
