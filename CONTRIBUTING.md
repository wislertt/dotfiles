<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# Contributing

## Read first

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff to one.
- Read `docs/agents/pstack/comment-sicko.md` and `docs/agents/pstack/unslop.md` before reviewing a diff.
- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.
- Read `docs/adr/` before changing a decision already made.

## Setup and checks

- Install [mise](https://mise.jdx.dev/installing-mise.html), then the `bake` CLI: `mise trust` and `mise install` when the repo's mise config lists bakefile, else `mise use -g uv 'pipx:bakefile[extras=locked]'`. The alternative is `uv tool install "bakefile[locked]"`. [Set up a fresh clone](https://bakefile.wisl.dev/getting-started/installation#set-up-a-fresh-clone) has the details.
- Set up the repo: `bake setup-dev`, which needs only mise. `-s` also updates the machine's own packages (macOS only for now), and `-f` runs only the project steps, once the tools are installed.
- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you open a pull request): `bake test`. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
- Update tools and dependencies: `bake update`.
- Every other command: `bake --help`.

## Workflow

- Releases are cut from the `main` branch.
- CI runs these checks on a pull request: `test`, `pre-commit`, `test-e2e-fresh-machine`.
- CI gives each pull request a version with zerv.
- On a pull request from a fork, CI skips the generated jobs that deploy or write, such as `tag-pre-release`. A skipped job there is not a failure.
- A push to `main` runs CD: semantic-release cuts the next `vX.Y.Z` tag and a GitHub release when one is due.
- A push while CD runs waits its turn: cancelling semantic-release halfway leaves a half-done release.
- Each machine commits dotfiles work to its Working branch, `working-<machine tag>`, in both repos: `bake -g commit` from any directory, with `--push` to back it up.
- A new worktree has an empty `private/`. Fill it before any `bake update` or `bake setup-dev` there: one that starts with it empty can drop the private Global skills. Run `git submodule update --init private`; when the pinned commit is not pushed, fetch it from the main checkout: `git -c protocol.file.allow=always -c submodule.private.url=<main checkout>/private submodule update --init private`, then point its `origin` back at GitHub, so a later push does not land in the main checkout: `git -C private remote set-url origin https://github.com/wislertt/dotfiles-private.git`.
- Then, in the new worktree, run `uv sync --all-extras --all-groups --frozen`, and set `MISE_TRUSTED_CONFIG_PATHS=<worktree>:<worktree>/private` on `bake` and `git commit`, which trusts its mise configs without writing trust state.
- `bake -g sync-status` shows where both repos stand against origin/main and the next step.
- `/sync-dotfiles` runs Sync: it squash merges the working branch into local main, private first, runs `bake lint` and the unit tests, pushes main, repoints public at the new private main, lands public the same way, brings main back to this machine (`bake apply`, and a note when `bake setup-dev` is needed) and watches both CD runs. With nothing to land, it only brings main back.
- A change only CI can check (CI workflows, bootstrap, anything only Linux CI runs) lands through a PR instead, public first: Sync opens each PR as a draft, waits for CI, marks it ready and squash merges it, then bumps public's pointer and finishes as a local landing does. A failing check stops it with the PR open, and the next `/sync-dotfiles` resumes it. `/sync-dotfiles pr` or `local` overrides the choice. Why work lands locally by default: [docs/adr/0005-work-lands-locally-by-default.md](./docs/adr/0005-work-lands-locally-by-default.md).

## Tickets

Work is tracked as markdown files under `.tracker/`, committed to git. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.

## More to read

- Conventions (Four homes, secrets, bake verbs, conduct): [AGENTS.md](./AGENTS.md). Vocabulary: [GLOSSARY.md](./GLOSSARY.md). Decisions and their reasons: [docs/adr/](./docs/adr/).
- Layout, link targets and where a new bake command goes: [docs/reference/layout.md](./docs/reference/layout.md).
- What Apply, Setup, Update and Use do, and the fresh-machine steps: [docs/reference/four-times.md](./docs/reference/four-times.md).
- What Tidy removes and the Keep lists: [docs/reference/tidy.md](./docs/reference/tidy.md).
- How Orca launches the agents, and what its settings do: [docs/reference/orca.md](./docs/reference/orca.md).
- `bake test` runs the unit tests and `bake test-integration` runs the slow ones in a throwaway `HOME`.
