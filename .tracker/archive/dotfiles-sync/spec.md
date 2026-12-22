# Commit and Sync dotfiles from anywhere, on the Factory

Status: ready-for-agent

## Problem Statement

`bake -g` runs the dotfiles bakebook from any directory, but committing dotfiles work means switching to the dotfiles checkout and handling two repos by hand: the private companion first, then public with the new submodule pointer. Every machine works on the same branch name, so two machines can collide. Getting work onto main is a manual chain with an easy-to-miss trap: both repos squash merge, so after private lands, the commit public's `private` pointer records exists only on private's working branch and public must be repointed at the new private main. Doing every change through a PR is slow for a personal dotfiles repo, yet some changes do need CI to check them. Separately, dotfiles does not yet use bakelib's Factories, so its Steering files (agents docs, tracker layout, glossary map) drift from every other repo the owner maintains, and private-only tickets and terms have no tracked home.

## Solution

- `bake -g commit` commits both repos from any directory onto a per-machine branch, `working-<machine tag>`, private first and public with the new pointer.
- `bake -g sync-status` prints where both repos stand and the next step, as a table for the owner and JSON for the skill.
- A Global Own skill, `dotfiles-sync`, runs **Sync**: it lands this machine's working branch on main in both repos (locally by default, through a PR it merges once CI passes when CI must check the change), watches CD, then brings main back to this machine.
- Both repos adopt bakelib's `BaseFactory` and `LocalMarkdownTrackerFactory` on the latest bakefile, so each has the standard Steering files, its own tracker and, for private, its own glossary.

## User Stories

1. As the owner, I want to run `bake -g commit` from any directory, so that I can commit dotfiles work without switching to the checkout.
2. As the owner, I want one command to commit both repos, private first, so that public always records the private commit I just made.
3. As the owner, I want public's `private` pointer included in public's commit automatically, so that I never commit a stale pointer.
4. As the owner, I want a repo with no changes skipped, so that commit makes no empty commits.
5. As the owner, I want public committed with `chore: bump private` when the pointer is its only change, so that its message says what happened.
6. As the owner, I want each machine to work on `working-<machine tag>`, so that two machines never push to the same branch.
7. As the owner, I want the same branch name in both repos, so that I can see at a glance which branches belong together.
8. As the owner, I want the machine tag reused from the Signing key, so that no new identifier about the machine is published.
9. As the owner, I want commit to stage everything and list the files, so that I see what went in without a separate `git add`.
10. As the owner, I want `-m` to be optional with a default of `chore(wip): <n> files on <tag>`, so that quick saves cost no thought and are still valid Conventional Commits.
11. As the owner, I want commit to stay local unless I pass `--push`, so that pushing a backup off the machine is my choice.
12. As the owner, I want the first commit on a machine to rename private's old `working` branch and create public's branch from the current HEAD with my uncommitted changes, so that nothing I have in progress is lost.
13. As the owner, I want commit to put a detached private checkout back on its working branch before committing, so that no commit is made on a detached HEAD.
14. As the owner, I want `bake -g sync-status` to show each repo's branch, commits ahead of and behind origin/main, uncommitted file count and PR, so that I know where I stand in one look.
15. As the owner, I want sync-status to say whether public's pointer matches private main, so that a stale pointer is caught before it lands.
16. As the owner, I want sync-status to show the latest CD run on each main, so that I know whether main is healthy.
17. As the owner, I want sync-status to print a `next` step from a fixed rule, so that I know what to do without thinking.
18. As the dotfiles-sync skill, I want `sync-status --json`, so that I decide my next step from one cheap call instead of many git commands.
19. As the owner, I want to run `/dotfiles-sync` to land this machine's work on main, so that one command replaces the manual chain.
20. As the owner, I want my asking for a sync (the words "sync dotfiles" or "sync all", or a typed `/sync-dotfiles`), not the skill starting, to count as my permission to commit what is uncommitted, squash merge and push main for that run, so that I am not asked for each step.
21. As the owner, I want Sync to rebase the working branch onto origin/main first, so that landing never overwrites another machine's work.
22. As the owner, I want Sync to stop and hand a rebase conflict to me, so that conflicts are resolved by a person.
23. As the owner, I want Sync to write one Conventional Commit message from the whole diff and commit with it without asking, so that main's history and semantic-release's version bump are right without a stop per repo.
24. As the owner, I want Sync to squash merge into local main by default, so that most changes land without a PR.
25. As the owner, I want Sync to run `bake lint` and the unit tests before pushing main, so that a broken change does not reach main.
26. As the owner, I want Sync to stop with main unpushed when a check fails, so that I can fix it first.
27. As the owner, I want private landed and pushed before public on a local landing, and public's PR merged before private's on the PR path, so that public's pointer can name a commit on private main and private's CI, which checks out public main, sees public's change.
28. As the owner, I want Sync to pin public's `private` at private main in every public landing and every public PR, then bump it once private lands, so that public never records a commit that exists only on a working branch.
29. As the owner, I want Sync to watch both CD runs after pushing and report the result, so that I know when something fails.
30. As the owner, I want a CD failure reported and never reverted automatically, so that I decide how to fix it.
31. As the owner, I want Sync to choose a PR, with its reason, when the change touches CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or something only Linux CI can check, so that risky changes get CI before they land.
32. As the owner, I want to override the suggestion with `pr` or `local`, so that I have the final say.
33. As the owner, I want Sync to open the PR as a draft, wait for its checks, mark it ready and squash merge it with the Conventional Commit title, so that one command runs the whole round with CI as the gate.
34. As the owner, I want a failing check to stop Sync with the PR open, and running `/dotfiles-sync` again to resume it (push new commits, wait, merge, go on), so that I need no special keyword.
35. As the owner, I want the CI waits and merges to run in Sync's background subagent, so that my session stays free while CI runs.
36. As the owner, I want the working branch hard-reset to main after it lands, so that the next round starts clean without fake conflicts from the squash.
37. As the owner, I want the reset to happen only once nothing is left that did not land, so that no work is lost.
38. As the owner, I want the remote working branch deleted after it lands, so that old backups do not pile up.
39. As the owner, I want Sync to bring other machines' landed work to this machine (fast-forward main, rebase my working branch, update the submodule, run `bake apply`), so that every machine converges.
40. As the owner, I want Sync to tell me when `bake setup-dev` is needed, so that new tools are installed when I choose.
41. As the owner, I want Setup and Update to skip the private submodule sync quietly when private is on this machine's working branch, pointing me to `/dotfiles-sync`, so that they neither warn on every run nor detach my branch.
42. As the owner, I want Sync to be a defined term in the glossary, so that "sync" means one thing in this repo.
43. As the owner, I want the decision to land locally by default recorded as an ADR, so that a future reader knows why this repo differs from my PR-first habit.
44. As the owner, I want public to use `BaseFactory` and `LocalMarkdownTrackerFactory`, so that its Steering files match my other repos.
45. As the owner, I want private to use the same Factories, so that private-only tickets have a tracked home with the same layout.
46. As the owner, I want private to have its own glossary for terms that only make sense privately, with its glossary map pointing to public's glossary too, so that no private term leaks into public.
47. As the owner, I want the Four homes test to decide which repo a ticket or term goes in, so that placement needs no new rule.
48. As the owner, I want public's `AGENTS.md` cut under the Factory's budget by moving reference detail to linked docs, so that agents load less and lint passes.
49. As the owner, I want the existing tracker folders in both repos sorted into active, backlog or archive by status, shown to me before they move, so that the tracker-layout check passes without losing tickets.
50. As the owner, I want both repos on the latest bakefile, so that they get the current Factory behaviour.
51. As the owner, I want the Sync flow described in `CONTRIBUTING.md`'s Workflow block, so that the flow is written where contributors look.

## Implementation Decisions

- **Order of work:** the Factory adoption lands first, the old way. `commit` and `sync-status` build on it, then the `dotfiles-sync` skill with the glossary, CONTRIBUTING and ADR text.
- **Factories:** both bakebooks add `LocalMarkdownTrackerFactory` and `BaseFactory`, as zerv did. `ZervFlowFactory` is not adopted: the hand-written CI and CD workflows stay. Private is its own git root, so root-only Spaces load there (it already runs `RenovateSpace`).
- **AGENTS.md budget:** cut, not raised. Rules and pointers stay; "Layout and commands", the Four times detail and the Tidy rules move to linked docs.
- **bakefile version:** both repos move to the latest release (0.0.113 at the time of writing).
- **New bake commands:** a new command mixin for `commit` and `sync-status`, composed into the bakebook. Its logic (reading git facts into a snapshot, the commit plan, the status, the `next` rule) is pure and lives in a new core module, per the repo's mixin/core layering.
- **Branch name:** `working-<tag>`, where the tag is the existing `machine_tag()` of the hardware UUID (Linux: `/etc/machine-id`). Same name in both repos. Long-lived.
- **commit:**
    - Order: private, then public, with the pointer staged automatically. A repo with no changes is skipped.
    - Stages with `git add -A` and prints the file list.
    - Message: `-m`, or the default `chore(wip): <n> files on <tag>`. Public gets `chore: bump private` when the pointer is its only change.
    - `--push` pushes the working branch to origin.
    - First run: rename an existing `working` branch to `working-<tag>`. Otherwise create the branch from the current HEAD, keeping uncommitted changes. A detached private HEAD is put back on the working branch first. Nothing is discarded.
- **sync-status** shows, per repo: branch, ahead and behind origin/main, uncommitted count, and the PR from the working branch (number and state). It also shows the pointer check (public pins vs private main), the latest CD run on each main (status, age, URL), and `next`. Default output is a table; `--json` gives the same fields for the skill.
- **The `next` rule** is fixed, first match wins:
    1. uncommitted changes: commit;
    2. an open PR in either repo: resume it (wait for its checks, merge);
    3. a merged PR whose commits landed under new SHAs (squash or rebase merge): finish the PR;
    4. unlanded commits in a repo whose GitHub facts are unknown (gh did not answer, or the merged PR's head could not be fetched): stop, since the work may already be on main;
    5. private has unlanded commits: sync private;
    6. pointer stale: repoint;
    7. public has unlanded commits: sync public;
    8. either repo is behind origin/main: pull;
    9. a CD run is in progress or failed: watch or report;
    10. otherwise: up to date.
- **Bake commits and reports only.** Merging, PRs, conflicts, squash messages and CD watching are the skill's.
- **dotfiles-sync:** a Global Own skill in the private companion, linked from the checkout per ADR 0004. It covers what the global `git-fetch` skill does for these two repos. The owner asking for a sync (the words "sync dotfiles" or "sync all", or a typed `/sync-dotfiles`), not the skill starting, is the permission for that run to commit everything uncommitted in both repos (through `bake -g commit`), squash merge into local main and push main, and to mark ready and squash merge a PR whose checks pass. A PR whose checks fail stays open for the owner.
- **Local path, per repo, private first:**
    1. Fetch and rebase the working branch onto origin/main; stop on a conflict.
    2. Write one Conventional Commit message from the whole diff and commit with it without asking.
    3. Squash merge into local main.
    4. Run `bake lint` and the unit tests; on failure stop with main unpushed.
    5. Push main.
    6. For public, repoint `private` at private main first.
    7. Watch both CD runs and report. Never revert.
- **PR path:** chosen with a reason for changes to CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or anything only Linux CI can check; `pr` and `local` override. One run does the whole round in the background subagent, public first, then private, then the pointer:
    1. Open each PR as a draft, wait for its checks, mark it ready and squash merge it with the Conventional Commit title. CI is the gate, not an owner review.
    2. Public before private, since private's CI checks out public main and public's CI never reads private.
    3. Public's PR head pins `private` at private's origin/main, as one signed commit on top of the working branch built in a throwaway index, so the local branch and the private checkout stay put. Once private lands, public's pointer lands locally as `chore: bump private`.
    4. A failing check stops the run with the PR open and nothing merged. The next run reads `wait-for-pr` and resumes: push new commits, wait, merge, go on.
    5. CI waits run as a background command or in polling rounds under 9 minutes, since a Bash call ends at 10.
- **After landing:** fast-forward main, hard-reset the working branch to it only once nothing unlanded remains, and delete the remote working branch.
- **Bringing main back:**
    - Rebase this machine's working branch onto the new main, update the submodule and run `bake apply`.
    - Report when `mise.toml` or a Brewfile changed and `bake setup-dev` is needed.
- **Setup and Update** (amends ticket 07 of the enhancements spec): when private is on this machine's working branch, skip the submodule sync quietly with a pointer to `/dotfiles-sync`. The other skip reasons stay as they are.
- **Glossary:** Sync becomes a term ("land this machine's working branch on main in both repos, then bring main back"), and "sync" leaves the Avoid lists of Apply and Refresh. Private gets its own glossary. The Four homes test decides placement.
- **ADR:** "Work lands locally by default; a PR only when CI must check it".
- **Pushing straight to main** is possible: public main has no branch protection, and private's plan does not offer it.

## Testing Decisions

- A good test drives a command and checks what the owner can observe: branches, commits, the pointer, and the printed status. It does not check which git commands ran.
- **Seam 1, new:** `commit` and `sync-status` run against real temporary git repos. A fixture builds two bare origins and a public clone with private as a submodule, then sets up states: dirty, ahead, behind, stale pointer, old `working` branch, detached private, nothing to do. Each test runs the command and checks the repos and the `--json` output. `FakeCtx` (records commands, returns canned output) is not used here, because canned git output would test our own guesses about git. The pure core (status, `next` rule, commit plan) also gets plain unit tests on snapshots.
- **Seam 2, existing:** `bake lint` (steering, budget and tracker-layout checks) proves the Factory adoption in both repos.
- **Setup and Update skip:** extend the existing `FakeCtx` tests from ticket 07 with a working-branch case.
- **dotfiles-sync:** no automated test. One real local Sync on this machine, private and public, is recorded in its ticket.
- **Prior art:** `tests/unit/commands` and `tests/unit/core` for the layering; the private work-in-progress tests for the Setup and Update skip.

## Out of Scope

- `ZervFlowFactory` and generated CI and CD workflows (a separate ticket).
- Merging a PR whose checks failed.
- Automatic revert or rollback on a CD failure.
- Running `bake setup-dev` from Sync.
- Moving the `commit` and `sync-status` commands into bakelib.
- Branch protection on either repo.

## Further Notes

- semantic-release reads main's commit messages, which is why the squash message is written from the whole diff.
- The machine tag is already public in the Signing key's title on GitHub, so branch names reveal nothing new.
- The spec sits in the Factory's tracker layout (`active/`) ahead of the adoption, so phase 1 does not move it.
