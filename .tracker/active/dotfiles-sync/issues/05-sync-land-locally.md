# 05: `dotfiles-sync`: land locally

Status: ready-for-agent

Blocked by: 02, 04

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 19-30, 36-38, 42-43, 51).

**What to build:** a Global Own skill, `dotfiles-sync`, in the private companion. It reads `sync-status --json` and lands this machine's working branch on main locally in both repos, private first, then watches CD.

- [ ] Running the skill counts as permission to squash merge and push main for that run
- [ ] For each repo, private first: fetch, then rebase onto origin/main, stopping on a conflict for the owner
- [ ] One Conventional Commit message is drafted from the whole diff and confirmed by the owner before the squash merge into local main
- [ ] `bake lint` and the unit tests run before pushing; on failure the skill stops with main unpushed
- [ ] Public's pointer is repointed at the new private main before public lands
- [ ] Both CD runs are watched and the outcome reported; nothing is reverted automatically
- [ ] After landing, the working branch is hard-reset to main only once nothing unlanded is left, and the remote working branch is deleted
- [ ] Sync is a glossary term, and "sync" is removed from the Avoid lists of Apply and Refresh
- [ ] ADR 0005 is accepted, and `CONTRIBUTING.md`'s Workflow block describes Sync
- [ ] One real local Sync on this machine is recorded under Comments
