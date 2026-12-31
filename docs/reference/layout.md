# Layout and commands

A path written as private's `src/` is in the `private/` submodule, which mirrors this layout.

## Linked folders

- `src/bin` links to `~/.local/bin`, `src/config` to `~/.config`, `src/home` to `~`. Private's `src/{bin,config,home}` link to the same targets.
- The repo root itself links to `~/.config/bake` (a `[dotfiles]` entry in `mise.toml`), so this bakefile is the global bake: plain `bake` outside any project uses it, and `bake -g` uses it inside one.
- `~/.gitconfig` is not a link: Apply creates it empty when missing and never changes it, so `git config --global` writes land there instead of the linked `~/.config/git/config`.
- A new file in an existing group needs nothing. A new target needs a group in `mise.toml` (`[dotfile_groups.*]` and `bootstrap.dotfile_groups`); private groups go in `mise.private.toml`, loaded with `-E private` when `private/` exists.
- Zsh modules are `src/config/zsh/conf.d/<NN>-<name>.zsh`, loaded in order: 10 path, 20 tools, 30 aliases, 40 claude. Public modules use 10-49, private modules use 50-89. Pick the next free number in the range that fits.

## Files read from the repo

- `src/lib` is not linked: scripts and `bake` read it from the repo. It holds the shared env files, the Brewfiles, the Keep lists, `tidy.toml` (the repos roots Tidy reads for Rust pins and git worktrees; private's own `tidy.toml` names the scratch folder), `sudo-askpass` (bake runs commands without a terminal, so `brew bundle` gets `SUDO_ASKPASS` and a cask's sudo asks in a dialog; casks also run with `--adopt`), and `macos/*.sh`: one settings script per area, enforced by every Apply.
- Machine list: `machines.toml` in private's `src/lib/` maps a serial number (Linux: `/etc/machine-id`) to `{ name = "...", roles = [...] }`. Setup asks for the name on an unlisted machine and adds it there; anything that needs the name (the Signing key title) gets it from `_machine_name()`, which fails with "run `bake setup-dev`" when there is none (CI sets `DOTFILES_MACHINE_NAME`). A role adds `Brewfile.<role>` and `keep.<role>.toml` in private's `src/lib/` on that machine only; an unlisted machine gets the base files. `bake lint` checks every role Brewfile and that each role in the list has a file.

## Partly owned files and skills

- `src/merge` and private's `src/merge` are not linked: they hold the owned keys of each Partly owned file, laid out like the target under `~`, with a `merge` entry in `mise.toml` or `mise.private.toml`.
- Claude Code's `permissions` and `hooks` lists: for each key, Apply combines `settings.<key>.json` in private's `src/merge/.claude/` with the entries Claude Code or another tool (Orca's hooks) added (ours first) into `$XDG_STATE_HOME/dotfiles/claude/<key>.json` (default `~/.local/state`), read by the Tera merge source `src/merge/.claude/settings.<key>.json.tera` (it merges nothing before the first Apply), because mise's merge replaces a list. `bake apply --force` resets each list to ours, so a rule dropped from the source goes too.
- Global skills are installed in the library, linked where the private companion's lists say: Setup installs Upstream skills into the skill library (`$XDG_DATA_HOME/dotfiles/skill-library/.agents/skills`, default under `~/.local/share`), Own skills (private's `src/skills/<name>`) are never installed and Apply links each into the library from the checkout (ADR 0004, ADR 0006), and Apply links each skill on the user-level list (`USER_SKILLS` in the private companion, ADR 0007) into `~/.agents/skills` and on to `~/.claude/skills`, and removes the user-level links of the rest. Apply also links each skill on a repo link list (`REPO_LINKS`) into that repo's main checkout, outside its git. A skill's visibility is its own `SKILL.md` header (`disable-model-invocation`): dotfiles declare no levels and write no `skillOverrides`.
- `bake lint` fails on any `[dotfiles]` entry that would write a secret (`mode = "fnox"`, or a template that calls `secret(`).

## Tools and apps

- A command-line tool goes in `mise.toml` at `latest`; pin a version there only when a release breaks something, with a one-line comment why.
- A Python command-line tool needed from any directory goes in `src/config/mise/config.toml` as `"pipx:<name>"` (mise installs it with uv), never with `uv tool install`.
- bakefile is pinned twice: `mise.lock` pins the `bake` CLI, and `uv.lock` pins the project's own, which `bake -g` and `bake -C` run from `.venv`. A bakefile fix reaches those two only when `uv.lock` moves too.
- To take a bakefile release under 24 hours old, relock it alone from the previous lock:
    1. `uv lock --upgrade-package bakefile==<version>` for `uv.lock`.
    2. Rename `.mise/locks/pipx-bakefile/<old>~<hash>/` to the new version, set that version in its `pyproject.toml`, and run the same command there with `--default-index https://pypi.org/simple/`. This drops that folder lock's `exclude-newer`, so read uv's `Add` and `Update` lines: only bakefile, or a dependency it requires, may move.
    3. In `mise.lock`, set the version, the path and the digest (the sha256 of that folder's `uv.lock`). `mise lock --check` passes when they agree.
- A macOS GUI app goes in a Brewfile as a `cask` line, and nowhere else; the only other Brewfile line is `brew "mise"` (the bootstrap). `bake lint` checks both.

## Bake code

- The root `bakefile.py` re-exports `src/python/bakefile.py`, which only composes the command mixins into the bakebook, the bakelib Spaces and the Factories (`ZervFlowFactory`, `LocalMarkdownTrackerFactory`, `BaseFactory`).
- A new bake command (or bakelib hook family) is a new mixin in `src/python/commands/`, its pure logic (no bakelib import) goes in `src/python/core/`, and the mixin is added to the bakebook. Paths start from `core.repo.ROOT`. Tests mirror the layers in `tests/unit/commands/` and `tests/unit/core/`.
- The Workflow section of `CONTRIBUTING.md` comes from `CONTRIBUTING_WORKFLOW` in `src/python/commands/managed_content.py`: edit it there and run `bake mc sync`, which also updates `bake.lock`.
- The exception is `RepoSkillsMixin` (`src/python/commands/poc/repo_skills.py`, core in `src/python/core/poc/`): a PoC library mixin for other repos' bakebooks, kept out of this bakebook and importing only the shared skills core, waiting to move to bakelib when a repo first needs Repo skills.
- Commands: `bake lint` runs the format and lint checks; `bake apply`, `bake setup-dev`, `bake setup-fnox` and `bake update` are the Four times in [four-times.md](./four-times.md); `bake tidy` is in [tidy.md](./tidy.md). `bake -g commit` commits private, then public with the new pointer, to this machine's working branch `working-<machine tag>` in both repos (`--push` also pushes it); Setup and Update skip the submodule sync while private is on that branch. `bake -g sync-status` shows each repo's branch, ahead and behind origin/main (fetching first unless `--no-fetch`), uncommitted count, PR from the working branch and latest CD run on main, whether public's pointer matches private main, and the `next` step; `--json` gives the same fields. PR and CD facts come from `gh`. `bake -g list-bws` lists Bitwarden Secrets Manager secrets by name, project and last change; use it instead of `bws secret list`, which also prints values and notes.
