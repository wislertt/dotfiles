<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# AGENTS.md

Public dotfiles, linked with mise and driven by `bake`; the `private/` submodule holds whatever says who or where, and this bakefile is also the global bake (`bake -g`). macOS and Linux are tested in CI (the Fresh-machine job): keep new config portable where it is cheap, and guard anything macOS-only (the Brewfile apps are macOS-only).

## Commands

- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you open a pull request): `bake test`. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
- Read `CONTRIBUTING.md` before running any other command.

## Read before

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.
- Read `docs/reference/layout.md` before adding a file, a link target, a zsh module, a tool or a bake command.
- Read `docs/reference/four-times.md` before changing what Apply, Setup or Update do.
- Read `docs/reference/tidy.md` before changing Tidy, a Keep list, or what Apply, Setup or Update remove.

## Rules

### Four homes

- Put each thing in exactly one home:
    - **Bitwarden**: secret values only, named `sc-{env}-{issuer}-{scope}-{kind}` (`sc-p-…` real values in project `personal`, `sc-d-…` dummies for CI in project `ci`). Test: would leaking it cause harm?
    - **Public repo**: secret references (names in `fnox.toml`, never values) and config that is the same on every machine and reveals nothing about the owner. Test: could a stranger read it with no loss?
    - **Private repo** (the `private/` submodule): anything that reveals an account, employer or work setup, or is personal. Still no secret values. Test: does it say who or where?
    - **Disposable**: state a machine regenerates and nothing versions (service passwords, OAuth tokens, containers, `~/.aws/sso/cache`, `.venv`, `.scratch/`). Test: can it be deleted and rebuilt?

### Secrets and bake verbs

- Pass a secret to a program at start, as an env var: `NAME="$(bake secret get KEY)" some-command`.
- Never write a secret into a file we manage. A file a tool owns and writes itself is disposable: leave it alone.
- Keep each verb to its job: `bake secret refresh` only refreshes the cache, a fetch function only fetches.
- Put anything that starts or changes a service in a script in `src/bin/`.
- Assign every new thing to one of the Four times when it is added, and capture it in that step: Apply (`bake apply`), Setup (`bake setup-dev`), Update (`bake update`) or Use (a linked script or a shell start runs).
- Apply is a convergence command: what it enforces runs on every Apply, never gated on a changed-detection or run-count stamp; work too costly for every Apply belongs in Setup or Update by what it is, and a check too slow gets faster, not skipped.

### Conduct

- Do not print values from a secret-adjacent file. Check by length or hash, or copy to the clipboard.
- Put a temporary secret the agent needs (for example a CI token) into the gitignored `fnox.local.toml`, age-encrypted, never into `fnox.toml` (a bare `fnox set` writes there). The user stores it from the clipboard (`! pbpaste | fnox -c fnox.local.toml set -p bake-cache-age NAME_TMP`); the agent reads it with `fnox -c fnox.local.toml get NAME_TMP`, never prints it, and removes it when done (`fnox -c fnox.local.toml remove NAME_TMP`).
- Verify before claiming. Run it or read the file.
- Do not delete or stop something because it looks unused. Look at the target and ask.
- Do not name the account or employer behind a private choice in any public file.
- Use GitHub Issues on `wislertt/dotfiles` only when the owner asks for one.

## Agent skills

- **Issue tracker**: local markdown in `.tracker/`, committed. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.
- **Triage labels**: canonical names, unchanged. Read `docs/agents/triage-labels.md` before labelling a ticket.
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before naming a new class, command, option or step, or exploring code.
- **Debrief**: every session that changes the repo writes one before it reports its work done, unless it has no fact to report. Read `docs/agents/debrief.md` before writing it.
- **Retro**: read "Running a retro" in `docs/agents/steering.md` before acting on "run retro", and follow it. When the `retro` skill is installed, first open its skill file and do its step 1 (load `writing-for-agents`). "Running a retro" replaces its steps 2 to 4. Without the skill, follow "Running a retro" alone.
