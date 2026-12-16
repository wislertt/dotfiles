# 07: `dotfiles-sync`: PR path

Status: resolved

Blocked by: 05

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 31-35).

**What to build:** when CI must check a change, Sync lands it through a PR in one run: it opens the PR as a draft, waits for CI, marks it ready and squash merges it, public first, then private, then the pointer.

- [x] A PR is suggested, with its reason, for changes to CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or anything only Linux CI can check
- [x] `pr` and `local` override the suggestion
- [x] The skill pushes the working branch and opens a draft PR, with public's PR pinning `private` at private's origin/main
- [x] It waits for the checks in the background subagent, then marks the PR ready and squash merges it with the Conventional Commit title, public's PR before private's
- [x] A failing check stops the run with the PR open, and the next run resumes it
- [x] The next run detects the merge from the PR's state and continues: fast-forward, reset, delete the remote branch and, once private has landed, bump public's pointer
- [x] Checked by a real PR round recorded under Comments

## Comments

- 2026-12-15: Verified the design point with real git in `tests/unit/commands/test_sync_status.py`. After a squash-merged PR, the working branch's commits are not on origin/main by SHA, so `ahead` stayed 1 and `next` said `sync-private`. `gh pr list --head <working> --state all --limit 1` also keeps returning the last merged PR on later rounds. The merge detection lives in code, not the skill. `sync-status` asks gh for the PR's `headRefOid` (`pr.head_sha` in the JSON). When the PR is merged, `read_snapshot` (`src/python/core/sync.py`) counts commits that head holds as `landed_by_pr`, not `ahead`, fetching `refs/pull/<n>/head` when the head commit is missing locally (branch deleted after the merge, review fixes pushed on GitHub). The `next` rule gets `finish-pr` after `wait-for-pr`, then `github-unknown`, which holds the landing when gh did not answer or the head could not be fetched, before `sync-private`. An earlier round's merged PR shares no commits with the reset working branch, so it counts 0 and changes nothing. The skill (`private/src/skills/dotfiles-sync/SKILL.md`) adds three sections. Choose the route matches path rules and names the matched files in its reason; `pr` and `local` arguments override it, and the owner who disagrees closes the draft PR and reruns with `local`. Open a PR pins private in public on the working branch, writes a Conventional Commit title for the squash, force-with-lease pushes the working branch, runs `gh pr create --draft` and stops. Finish a merged PR fast-forwards main, resets the working branch when `ahead` is 0 and the PR's files on main match it, else runs `git rebase --onto origin/main <head>` to keep later work, and deletes the remote branch. A PR merged with a merge commit lands its commits by SHA, so `next` reads `pull`, and Bring main back deletes the remote working branch once origin/main holds its tip. The real PR round is still open.
- 2026-12-15: Real PR round with `/dotfiles-sync pr` from a fresh session, no stops. Public [wislertt/dotfiles#17](https://github.com/wislertt/dotfiles/pull/17) merged first (07:51Z), then private [wislertt/dotfiles-private#11](https://github.com/wislertt/dotfiles-private/pull/11) (07:56Z), both squash merged by the skill once CI passed. Public main then got `chore: bump private` (278e399), and `bake -g sync-status` afterwards showed both repos 0 ahead and 0 behind, the pointer matching private main (1ba44b1), and CD success on both mains.
