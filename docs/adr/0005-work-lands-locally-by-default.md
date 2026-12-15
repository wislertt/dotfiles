# Work lands locally by default

Each machine commits to its own `working-<machine tag>` branch in both repos. Sync lands that branch on main by squash merging locally, running `bake lint` and the unit tests, and pushing main straight to origin. Private goes first, then public is repointed at the new private main. A draft PR is used only when CI must check the change: CI workflows, bootstrap (mise tools, Brewfiles, Setup code) or anything only Linux CI can check. Running Sync is the owner's permission to commit everything uncommitted, squash merge and push main for that run, so anything left uncommitted lands with it. The owner still merges every PR.

My other repos open every change as a PR. This repo has one author and many machines. Most changes are config that lint, the unit tests and a local `bake apply` check, and CD runs the full suite (including the Fresh-machine job) after every push to main. A PR for each change adds a wait without adding a check, and it adds the pointer trap: after a squash-merged private PR, public must be repointed by hand.

Consequences:

- Main can briefly hold a change that fails CD. Sync watches CD and reports the failure, and the fix lands as a new commit with no automatic revert.
- The squash message on main drives semantic-release, so Sync writes it from the whole diff, picking the type the whole change earns. It does not ask: a wrong message is fixed by the next commit's type, not by a stop on every Sync.
- Two machines never share a branch, and a working branch is hard-reset to main after it lands, so no rebase fights its own squash.
- Neither repo can protect main from direct pushes without breaking this flow.

Alternatives rejected:

- PR for every change: slow for a single author, and it doubles the pointer handling.
- One shared `working` branch: two machines collide.
