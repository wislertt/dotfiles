# dotfiles

Machine setup for my computers, linked with [mise](https://mise.jdx.dev) and driven by `bake`. CI tests the Fresh-machine path on macOS and Linux; the Brewfile apps are macOS-only. Private parts live in the `private/` submodule ([dotfiles-private](https://github.com/wislertt/dotfiles-private)).

## Four homes

Each thing lives in exactly one home.

- **Bitwarden**: secret values only, named `sc-{env}-{issuer}-{scope}-{kind}` (`sc-p-…` real values in project `personal`, `sc-d-…` dummies for CI in project `ci`).
- **Public repo**: secret references (names in `fnox.toml`, never values) and config that is the same on every machine and reveals nothing about the owner.
- **Private repo** (the `private/` submodule): anything that reveals an account, employer or work setup, or is personal. Still no secret values.
- **Disposable**: see the disposable-home list in [AGENTS.md](AGENTS.md).

## Four times

- **Apply** (`bake apply`): links the dotfiles, enforces the macOS settings scripts, then asserts.
- **Setup** (`bake setup-dev`): installs what is missing (mise tools, and on macOS the Brewfile apps), never upgrades mise tools, ends with Apply and the Signing key.
- **Update** (`bake update`): upgrades tools and, on macOS, Brewfile apps, then prunes the old versions and caches it replaced, on demand.
- **Use**: not a command. Whenever a linked script or shell start runs.

Terms are in [GLOSSARY.md](GLOSSARY.md), decisions in [docs/adr/](docs/adr/).

## New machine

1. Install [mise](https://mise.jdx.dev). Until the first Apply links the shell config, put its shims on the path: `export PATH="$HOME/.local/share/mise/shims:$PATH"`.
2. Log in to GitHub with `mise x gh -- gh auth login`, which runs gh without installing it. Decline when it offers to be your Git credential helper. At that prompt, choose `Continue without it`. If it asks `Authenticate Git with your GitHub credentials?` instead, answer `No`. Git Credential Manager does that job once `bake setup-dev` is done. Then clone the repo. The `private/` submodule needs the login, so use this command:
   `git -c credential.helper='!mise x gh -- gh auth git-credential' clone --recurse-submodules https://github.com/wislertt/dotfiles.git`
3. `gh auth login` writes `~/.config/gh/config.yml`, a file Apply links and never overwrites; move it aside: `mv ~/.config/gh/config.yml ~/.config/gh/config.yml.bak`.
4. `mise install` (brings `bake`).
5. `bake setup-fnox`: creates the age key, asks for the Bitwarden token and stores it age-encrypted.
6. `bake setup-dev`: installs tools and, on macOS, the apps in `src/lib/Brewfile`, reports whether the Bitwarden token is stored, then links the dotfiles (`bake apply`), installs the global tools the links declare, and sets up the Signing key.

The same commands run in CI as the Fresh-machine job (workflow `test-e2e-fresh-machine`) on macOS and Linux, with throwaway secret values and without the private companion.

## macOS-only

The Brewfile apps (`src/lib/Brewfile`, casks plus mise itself) are installed on macOS and skipped elsewhere. Everything else is meant to be portable.

## Everyday

`bake update` upgrades tools and, on macOS, the Brewfile apps, only when you run it, then removes the old versions and caches it replaced (`mise prune`, `uv cache prune` and, on macOS, `brew cleanup`).

`bake apply` links the dotfiles into `~`, runs every macOS settings script (so a setting the system or you reverted is repaired on every Apply; the Dock may restart), then asserts (age key present, Bitwarden token stored, each declared secret resolves). It prints no secret values, but resolving a secret may contact the secret store. If the assert fails, it reports what is missing; on a new machine `bake setup-fnox` sets up the age key and token.

The repo root is also linked to `~/.config/bake`, which makes this the global bake: after `bake apply`, `bake <command>` works from any folder without a `bakefile.py`, and `bake -g <command>` reaches it from inside another project. It needs bakefile 0.0.87 or newer (earlier versions fail from a folder that has its own `src/__init__.py`).

`bake tidy` lists Strays: anything installed that no mise config, Brewfile or Keep list accounts for (Homebrew formulas and casks, `uv tool`, `cargo install`, global npm and pnpm packages, dead links on `PATH`, old tool-manager folders, apps, copies of a mise tool elsewhere on `PATH`, unknown files in `~/.local/bin`, Rust toolchains other than `stable`, `beta` and `nightly` that no repo pins). The repos read for `rust-toolchain.toml` and `rust-toolchain` pins are named in `src/lib/tidy.toml`; only repo roots one or two folders down are read. It also covers expired GitHub signing keys and ones that never expire, and every SSH key on the GitHub account (git uses HTTPS). It removes each Stray it can with the manager that owns it, without asking, and lists the rest with the command to run: anything needing sudo, apps, unknown `~/.local/bin` files, copies of a mise tool, signing keys that never expire and GitHub SSH keys. Run `bake tidy --check` first: it lists everything, removes nothing and fails if there are any. To keep a Stray, add `"kind:name" = "reason"` to `src/lib/keep.toml` (or `private/src/lib/keep.toml` if it says who or where). A plain run also counts what only you can judge (git worktrees and branches, scratch folders, Docker images and volumes) and removes none of it. `bake tidy -s` also clears the caches that rebuild themselves, `bake tidy -a` adds Mole, which also empties the Trash unless Mole's whitelist (`~/.config/mole/whitelist`) names `~/.Trash`, and `bake tidy --plan` lists every step ([docs/reference/tidy.md](./docs/reference/tidy.md)). See ADR 0003.

## Conflicts

`bake apply` never overwrites a regular file. If one already exists at a target, Apply names it, leaves it untouched and exits non-zero: move or delete it, then rerun. `bake apply --force` overwrites every conflicting file, not only that one, and, with the private companion, resets the Claude Code permission and hook lists we declare, dropping entries added to them by Claude Code or another tool. Apply does replace a symlink that points elsewhere; only the link changes.

## Private companion

With `private/` checked out, Apply also loads the private groups (declared in `private/mise.private.toml`, linked from the repo root; see ADR 0001). Without it the public groups apply on their own.

## Check

`bake test` runs the unit tests. `bake test-integration` runs the real `mise` in a throwaway `HOME`: apply, apply again, conflict refusal, a public-only clone, private loading and overlap rejection.
