# 04: `bake -g sync-status`

Status: resolved

Blocked by: 03

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 14-18).

**What to build:** `bake -g sync-status` shows, in one look, where both repos stand and the next step. `--json` gives the same fields for the skill.

- [x] Per repo: branch, commits ahead of and behind origin/main, uncommitted count, and the PR from the working branch (number and state)
- [x] Whether public's pointer matches private main
- [x] The latest CD run on each main: status, age, link
- [x] A `next` line from the fixed rule in the spec, first match wins; an open PR means waiting for the owner
- [x] The default output is the spec's table; `--json` gives the same fields
- [x] Tested on the real-git fixture for each state (dirty, ahead, behind, stale pointer, open PR, up to date), with unit tests for the `next` rule
- [x] `bake lint` passes

## Comments

- 2026-12-15: Done. `sync-status` sits in `SyncMixin` (`src/python/commands/sync.py`); the facts, the `next` rule, `gh` parsing, the table and the JSON are pure in `src/python/core/sync.py`. Choices the ticket left open: `next` checks an open PR right after uncommitted changes (committing stays safe while a PR is open, landing does not); a running CD run (`watch-cd`) wins over a failed one (`report-cd`); the command fetches origin first so behind is current, and `--no-fetch` skips it; when `gh` cannot answer, PR and CD read as unknown (`"github": false`) and the rule skips them; behind origin/main alone still reads `up to date`, because the spec's rule has no step for it. `gh` facts come through `SyncMixin._github`, which the end-to-end tests replace with canned data; everything else runs real git on the fixture.
- 2026-12-15: Review fix. The final `next` rule, first match wins:
    1. `commit`: uncommitted changes in either repo.
    2. `wait-for-pr`: an open PR from the working branch in either repo.
    3. `sync-private`: private has unlanded commits, counted on HEAD and on `working-<tag>` together, so a detached or on-main private cannot hide them (HEAD alone when the branch does not exist yet).
    4. `repoint`: the pointer is stale. The pin compared with private main is public HEAD's when public has unlanded commits, else public origin/main's. So after another machine lands both repos, a public that is only behind is not stale.
    5. `sync-public`: public has unlanded commits.
    6. `pull`: either repo is behind origin/main with nothing above to do (bring main back). It sits before the CD steps because it is local work, and a CD run on main does not block it.
    7. `watch-cd`: a CD run on main is in progress.
    8. `report-cd`: the latest CD run on main failed.
    9. `up-to-date`.
- 2026-12-15: The `--json` `pointer` object gains `main_pinned` (the private commit public's origin/main records); `pinned` stays public HEAD's. The core is now `src/python/core/sync.py` (Repo, working branch name, snapshot), `sync_commit.py` and `sync_status.py`; the real-git fixture is `tests/unit/commands/sync_repos.py`.
