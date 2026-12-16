# 06: `dotfiles-sync`: bring main back

Status: resolved

Blocked by: 05

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 39-40).

**What to build:** when another machine has landed work, Sync brings it to this machine, so every machine converges.

- [x] Main is fast-forwarded and this machine's working branch rebased onto it, which is safe because its own commits have not landed
- [x] The submodule is updated and `bake apply` runs
- [x] The skill reports when mise tools or a Brewfile changed and `bake setup-dev` is needed, without running it
- [x] Works when there is nothing to land, as a plain pull
- [x] ~~Checked by a real run after another machine has landed work, recorded under Comments~~ (out of scope, see Comments)

## Comments

- 2026-12-15: Built in `private/src/skills/dotfiles-sync/SKILL.md` as a Bring main back section. It runs inline on `next: pull` (seconds of local work, no CD to watch) and in the background subagent after a landing, before Watch CD, so both end in the same state. `sync-status` already emitted `pull`, so no code changed beyond the CONTRIBUTING.md Workflow text. The ticket left three choices open. "Update the submodule" keeps private on its branch (fast-forward main, rebase `<working>`) and checks it equals public's pin, since `git submodule update` would detach it. The `bake setup-dev` note lists only what other machines changed (`git diff <tip>...origin/main` over the mise and Brewfile paths, taken before anything moves), not this machine's own edits. The rebase runs only when `<working>` has no commits over origin/main, so a branch Land a repo left unreset is not replayed onto its own squash. On `repoint` or `sync-public`, private now catches up to its origin/main before public pins it, which closes a stop in Land a repo step 4 when another machine had landed private.
- 2026-12-15: The real run after another machine has landed work is out of scope: the owner has no second machine landing work now.
