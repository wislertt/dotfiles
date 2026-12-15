# 05: `dotfiles-sync`: land locally

Status: ready-for-agent

Blocked by: 02, 04

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 19-30, 36-38, 42-43, 51).

**What to build:** a Global Own skill, `dotfiles-sync`, in the private companion. It reads `sync-status --json` and lands this machine's working branch on main locally in both repos, private first, then watches CD.

- [x] Running the skill counts as permission to squash merge and push main for that run
- [x] For each repo, private first: fetch, then rebase onto origin/main, stopping on a conflict for the owner
- [x] One Conventional Commit message is drafted from the whole diff and confirmed by the owner before the squash merge into local main
- [x] `bake lint` and the unit tests run before pushing; on failure the skill stops with main unpushed
- [x] Public's pointer is repointed at the new private main before public lands
- [x] Both CD runs are watched and the outcome reported; nothing is reverted automatically
- [x] After landing, the working branch is hard-reset to main only once nothing unlanded is left, and the remote working branch is deleted
- [x] Sync is a glossary term, and "sync" is removed from the Avoid lists of Apply and Refresh
- [x] ADR 0005 is accepted, and `CONTRIBUTING.md`'s Workflow block describes Sync
- [ ] One real local Sync on this machine is recorded under Comments

## Comments

- 2026-12-15: Built. The skill is `private/src/skills/dotfiles-sync/SKILL.md`, an Own skill declared in `private/src/python/global_skills.py` and user-invoked only (`disable-model-invocation`), since it pushes main. `sync-status --json` gains `working_branch`, so the skill reads the branch name instead of rebuilding the Machine tag. Choices the ticket left open: commits sitting on local main with no Working branch are moved onto a new one before landing; a pointer-only public lands as `chore: bump private`; `pull` and an open PR stop the skill with a report, for tickets 06 and 07. ADR 0005 already stood in `docs/adr/` with no status line, as every ADR here, so it needed no change. The real Sync is not recorded yet.
