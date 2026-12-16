# 05: `dotfiles-sync`: land locally

Status: resolved

Blocked by: 02, 04

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 19-30, 36-38, 42-43, 51).

**What to build:** a Global Own skill, `dotfiles-sync`, in the private companion. It reads `sync-status --json` and lands this machine's working branch on main locally in both repos, private first, then watches CD.

- [x] Running the skill counts as permission to commit what is uncommitted, squash merge and push main for that run
- [x] For each repo, private first: fetch, then rebase onto origin/main, stopping on a conflict for the owner
- [x] One Conventional Commit message is written from the whole diff, without asking, before the squash merge into local main
- [x] `bake lint` and the unit tests run before pushing; on failure the skill stops with main unpushed
- [x] Public's pointer is repointed at the new private main before public lands
- [x] Both CD runs are watched and the outcome reported; nothing is reverted automatically
- [x] After landing, the working branch is hard-reset to main only once nothing unlanded is left, and the remote working branch is deleted
- [x] Sync is a glossary term, and "sync" is removed from the Avoid lists of Apply and Refresh
- [x] ADR 0005 is accepted, and `CONTRIBUTING.md`'s Workflow block describes Sync
- [x] One real local Sync on this machine is recorded under Comments

## Comments

- 2026-12-15: Built. The skill is `private/src/skills/dotfiles-sync/SKILL.md`, an Own skill declared in `private/src/python/global_skills.py` and user-invoked only (`disable-model-invocation`), since it pushes main. `sync-status --json` gains `working_branch`, so the skill reads the branch name instead of rebuilding the Machine tag. Choices the ticket left open: commits sitting on local main with no Working branch are moved onto a new one before landing; a pointer-only public lands as `chore: bump private`; `pull` and an open PR stop the skill with a report, for tickets 06 and 07. ADR 0005 already stood in `docs/adr/` with no status line, as every ADR here, so it needed no change.
- 2026-12-15: Real local Sync on this machine (`working-d06044`), from a separate session. Private landed as `33267fc` (v0.0.12), then public, repointed at it, as `6055c6e` (v0.0.15); both CD runs passed, and both working branches were reset to main. It also moved three commits sitting on local main onto the working branch first. Owner feedback: the confirm prompt for each squash message cost a stop per repo, and watching CD kept the session busy. The skill now commits without asking (spec story 23 and ADR 0005 amended) and hands the landing and the CD watch to one background subagent. Staying on the working branch afterwards is by design. Later the same day, at the owner's request, the skill also commits uncommitted work itself (`bake -g commit` with a message from the diff) instead of stopping on `commit`.
