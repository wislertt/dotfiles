# Tidy removes Strays without asking, with Keep lists

`bake tidy` finds Strays (anything installed that no mise config, Brewfile or Keep list accounts for) and removes each one it can with the manager that owns it, without asking. It runs `brew uninstall` (then `brew autoremove`) for a formula or cask in Homebrew's own `brew bundle cleanup` listing (without `--force`) for every Brewfile, with formulas limited to `brew leaves`. It also runs `uv tool uninstall`, `cargo uninstall`, `npm uninstall -g`, `pnpm remove -g`, `rustup toolchain uninstall` for a numbered or dated Rust toolchain that no repo pins (rustup installs a pinned one again on the next build; channels are never Strays, and only `rust-toolchain.toml` and `rust-toolchain` at repo roots one or two folders under the roots in `src/lib/tidy.toml` are read, so the scan stays cheap), `rm` for a dead link, make-writable-then-remove for a leftover tool-manager folder in the home directory, and `gh api -X DELETE` (with the stored gh login) for a GitHub signing key that has expired. Some Strays are only named with the command to run: anything needing sudo, GUI apps, unknown regular files in `~/.local/bin`, copies of a declared mise tool, signing keys that never expire and SSH keys on the GitHub account (git uses HTTPS, so every SSH key is a Stray, but one may still be in use). Bake never runs sudo, never deletes an app (it may be MDM-managed or hold data), never reads or deletes a file that may hold credentials, and never deletes a key that may have been added by hand. If a removal fails, Tidy reports it, carries on with the rest and exits nonzero. `bake tidy --check` lists every Stray, removes nothing and exits nonzero if there are any. It is not run in CI, where the runner's preinstalled software would fail it.

This reverses v1's report-only choice, which rejected per-manager uninstall code as a maintenance burden for a job done once per tool. Drift turned out not to be once per tool: finding it by hand took a day at the end of v1, and it comes back. Each manager needs only a listing and an uninstall command. The owner wants tidying to need no decisions, so the declarations and Keep lists are the whole truth: what they do not account for goes. `--check` is the preview, and the Keep list is where anything worth keeping is recorded. The v1 Duplicates report becomes one kind of Stray (a copy of a declared mise tool elsewhere on `PATH`), so `bake duplicates` is gone: two commands over overlapping ground would drift. Such a copy is still only named, because the path tells the owner which manager owns it and Tidy does not guess. The v1 `clean-signing-keys` command goes the same way, since an expired key is a Stray too.

Keep lists are TOML files of `"kind:name" = "one-line reason"`, keyed as Tidy prints a Stray. `src/lib/keep.toml` is in the public repo. `private/src/lib/keep.toml` is read only when the private companion is checked out and holds entries that reveal an account, employer or work setup. An entry without a kind or a reason fails the run.

`bake tidy --caches` adds a second, opt-in pass over Disposable state, so one command does the full cleanup without a third cleanup verb beside `clean` and `tidy`. It runs `docker system prune --all --force` (when Docker is running), `uv cache clean` (Update's `uv cache prune` keeps every entry still referenced) and, on macOS, `mo clean`. Without a terminal Mole skips the system caches that need sudo, so bake still never runs sudo. Unused Docker volumes go only with `--volumes`, because a volume can hold a local database. The pass touches no Stray and reads no Keep list, and `--check` ignores it: caches always exist, so it would never pass.

Outside Tidy, only these remove:

- Update removes old versions and caches it replaced (`mise prune`, `uv cache prune` and, on macOS, `brew cleanup`, after its upgrades).
- Setup and Update delete this machine's stale signing keys from GitHub without asking: each GPG key with its key ID or Machine tag, except a current copy. They offer to delete other machines' expired `dotfiles:` keys.
- Setup, and Update after its `apm update`, delete a Global skill that the previous install deployed and the current lock does not, with its links. `apm` 0.39.1 keeps the folder of a skill the lock dropped (`install -g --frozen`), so a skill dropped on one machine would stay on every other one until Tidy named it. Setup records what each install deploys and deletes nothing else. Setup and Update also delete an earlier install's copy once the Skill library holds it (ADR 0006). Both keep a real folder in `~/.agents/skills` under a dropped Own skill's name, which may be its only copy.
- Apply, and so Setup, removes the skill links Tidy would: a broken link in a skills folder, a `~/.claude/skills` or Skill library link that names an undeclared skill, and a user-level link it made for a skill off the User-level list. A link holds no content and Apply owns the skill links, so a dropped skill should leave an agent no link to trip on until the next Tidy. Declared means in the bakebook or deployed by the lock. Apply leaves a name on a Keep list (`skill:` or `skill-link:`), a declared skill's broken link (Setup installs its target, and the Assert names it) and a Tool skill's link; a skill folder is still only named by Tidy. Apply also unlinks a Tool skill's Skill library link once the tool's folder is gone. It removes the repo links it recorded that the Repo link list no longer wants (ADR 0007).

Alternatives rejected:

- `brew leaves` and `brew list --cask` minus the Brewfile names: a formula a declared cask depends on is a leaf, so it would be removed. Homebrew's cleanup listing keeps it, and follows formula aliases and old names.
- Asking y/N for each Stray: every run would need decisions, and answers given on one run would not carry to the next. The Keep list records the decision once.
- Keep entries in the mise configs: they declare what to install, not what to leave alone.

## Amendment (2026-11-28): Setup removes a dropped Global skill

Setup removes a Global skill only when its previous install deployed it and the current lock no longer does. `apm` 0.39.1 never deletes a skill the lock dropped (`install -g --frozen` leaves the folder), so a skill dropped on one machine would stay on every other one until Tidy named it. Setup records the skills each install deploys and deletes only those, with Apply's Claude link; nothing it did not deploy is touched. Update does the same after its `apm update`. Everything else above stands.

## Amendment (2026-11-28): Apply removes the links of undeclared skills

Apply, and so Setup, removes a skill link that Tidy would remove, when the skill it names is undeclared: a broken link in `~/.agents/skills` or `~/.claude/skills`, or any link in `~/.claude/skills`. Declared means in the bakebook or deployed by the lock; a name on a Keep list (`skill:` or `skill-link:`) is left. A link holds no content and Apply owns the skill links, so dropping a skill from the bakebook should not leave an agent a link to trip on until the next Tidy. A declared skill's broken link stays (Setup installs its target, and the Assert names it), a Tool skill's link is never touched, and a skill folder is still only named by Tidy. Everything else above stands.

## Amendment (2026-12-28): Tidy runs in steps, and caches are tiers

`bake tidy` is a stepped command. This replaces the `--caches` paragraph above: `--caches` and `--volumes` are gone. The tier `strays` is the plain run, `caches` (`-s`) clears what rebuilds itself, and `heavy` (`-a`) adds Mole. A plain run stays safe at any time, and what slows other work is chosen on purpose.

- Tidy removes no Docker image or volume any more, only the build cache: an image may be in use soon and a volume can hold a local database. The step `by-hand` counts the ones no container uses. The build cache goes whole (`docker builder prune --all`): without `--all`, Docker keeps its helper and frontend images, which are build cache too.
- The uv cache is pruned (`uv cache prune`), not emptied, because running environments link into it.
- Each cache is cleared by the tool that owns it. One with no such command (npx's folder, the cargo registry) is left alone.
- `by-hand` also counts git worktrees and branches, scratch folders and Rust `target` folders. Removing them takes judgement, so bake only prints them.
- Homebrew's cleanup runs with `HOMEBREW_NO_AUTOREMOVE=1`, because it otherwise uninstalls formulas. Only `packages` does that.
- Mole gets no terminal input, so it cannot ask for a password. The claim above that bake never uses sudo through Mole was wrong: Mole uses a sudo session that is already active, and skips the system caches without one. It also empties the Trash unless its whitelist (`~/.config/mole/whitelist`) names `~/.Trash`, and has no option for one run that leaves it, so the step says so and stays in its own tier. Bake does not write Mole's whitelist: a whitelist file replaces Mole's defaults, and it is the owner's.
- What Tidy cannot read fails the step before it removes anything, a private repo that is not checked out and an unknown machine ID included. Read as empty, it would turn declared things into Strays. A Rust pin file that cannot be read counts too.
- The GitHub SSH keys are the exception: Tidy only names them, so in a plain run a listing `gh` refuses is a warning, and expired signing keys are still deleted. With `--check` it fails the step.
- A Rust toolchain rustup marks active or default is not a Stray, whether a repo pins it or not.
- `--check` covers the cache tiers too: it shows each tool's preview, or the command when there is none, and fails only on a Stray.

Everything else above stands.

## Amendment (2026-12-29): Update keeps the uv cache

Update no longer runs `uv cache prune`. It also deletes the environments of bakefiles with inline dependencies, live ones included, so each daily update made every such repo rebuild its own. bake removes the orphaned ones itself since 0.0.148, and `bake tidy -s` still prunes the cache.
