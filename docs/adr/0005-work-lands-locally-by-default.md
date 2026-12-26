# Work lands locally by default

Each machine commits to its own `working-<machine tag>` branch in both repos. Sync lands that branch on main by squash merging locally, running `bake lint` and the unit tests, and pushing main straight to origin. Private goes first, then public is repointed at the new private main. A PR is used only when CI must check the change: CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or anything only Linux CI can check. The owner asking for a sync (the words "sync dotfiles" or "sync all", or a typed `/sync-dotfiles`) is the permission to commit everything uncommitted, squash merge and push main for that run, so anything left uncommitted lands with it. Starting the skill gives no permission.

My other repos open every change as a PR. This repo has one author and many machines. Most changes are config that lint, the unit tests and a local `bake apply` check, and CD runs the full suite (including the Fresh-machine job) after every push to main. A PR for each change adds a wait without adding a check, and it adds the pointer trap: after a squash-merged private PR, public must be repointed by hand.

Consequences:

- Main can briefly hold a change that fails CD. Sync watches CD and reports the failure, and the fix lands as a new commit with no automatic revert.
- The squash message on main drives semantic-release, so Sync writes it from the whole diff, picking the type the whole change earns. It does not ask: a wrong message is fixed by the next commit's type, not by a stop on every Sync.
- Two machines never share a branch, and a working branch is hard-reset to main after it lands, so no rebase fights its own squash.
- Neither repo can protect main from direct pushes without breaking this flow.

Amendment (2026-12-15): Sync merges its own PRs once CI passes. CI is the gate, not an owner review, so one `/dotfiles-sync` runs the whole round: it opens each PR as a draft, waits for the checks, marks it ready and squash merges it with the Conventional Commit title. Public's PR goes first, since private's CI checks out public main and tests private's PR inside it, while public's CI never reads private. Public's PR pins `private` at private's origin/main, and public's pointer lands locally as `chore: bump private` once private lands. A failing check stops the run with the PR open, and the next run resumes it.

Amendment (2026-12-18): the Sync skill was renamed `/sync-dotfiles`; the 2026-12-15 amendment keeps its old name.

Alternatives rejected:

- PR for every change: slow for a single author, and it doubles the pointer handling.
- One shared `working` branch: two machines collide.

Amendment (2026-12-26): A sync no longer needs the owner's words every time. The owner's main agent session may start one itself when the working branch holds finished work and the last sync was a week or more ago, or when something broken needs the fix. It tells the owner before and after, and stops and asks when a check fails or when it finds uncommitted changes the owner hasn't approved. Merging a PR whose checks failed and reverting stay the owner's.
