# 03: `bake -g commit` on `working-<tag>`

Status: resolved

Blocked by: 01

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 1-13, 41).

**What to build:** from any directory, `bake -g commit` commits both repos to this machine's `working-<machine tag>` branch: private first, then public with the new pointer.

- [x] The branch name uses the existing machine tag and is the same in both repos
- [x] Commits private, then public with the pointer staged automatically; skips a repo with no changes
- [x] Stages everything and lists the files
- [x] Message: `-m`, or the default `chore(wip): <n> files on <tag>`; public gets `chore: bump private` when the pointer is its only change
- [x] Without `--push` nothing leaves the machine; `--push` pushes the working branch in both repos
- [x] The first run renames an old `working` branch, or creates the branch keeping uncommitted changes; a detached private HEAD is put back on its branch; nothing is discarded
- [x] Setup and Update skip the private submodule sync quietly when private is on this machine's working branch, pointing to `/dotfiles-sync`; the other skip reasons are unchanged
- [x] The logic is pure core code behind a new command mixin
- [x] A real-git fixture (two bare origins and a public clone with private as a submodule) tests the command end to end; the core has unit tests; the Setup and Update skip has a `FakeCtx` case
- [x] `bake lint` passes

## Comments

- 2026-12-15: Done. `SyncMixin` (`src/python/commands/sync.py`) holds `commit`; the pure core is `src/python/core/sync.py` (`RepoSnapshot`, `branch_step`, `commit_message`), and `MachineMixin._machine_tag()` reads the Signing key's tag for both commit and the Setup and Update skip. Choices the ticket left open: public's pointer-only commit is `chore: bump private` even with `-m`; one file reads `1 file`; a detached HEAD whose commits no local or remote branch holds stops the run before anything changes; `--push` pushes an existing working branch even when this run committed nothing. The real-git fixture is `tests/unit/sync_repos.py` with fixtures in `tests/unit/commands/conftest.py`; it is built once per session and copied per test.
