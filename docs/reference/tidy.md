# Tidy and Keep lists

`bake tidy` removes every Stray it can with the manager that owns it, without asking (expired GitHub signing keys included, and Rust toolchains other than `stable`, `beta` and `nightly` that no repo under `src/lib/tidy.toml`'s `repos` pins at its root), and names the rest.

- It is a stepped command: `bake tidy --plan` lists the steps. The steps run one at a time, in order. A step that fails does not stop the others, but the run then ends with an error. A missing tool is a skip.
- Tier `strays`, the plain run: `packages`, `leftovers`, `apps`, `github-keys` and `skills` look for Strays, and `by-hand` prints what only you can judge.
- Tier `caches` (`-s` adds it): `uv` (`uv cache prune`), `docker-build` (build cache only, never images or volumes), `homebrew`, `npm` (not npx's folder, which running processes use), `mise`, `trivy`, `pre-commit` and `languages` (Poetry without its virtualenvs, pip, Go). These caches rebuild themselves, but the next build or install is slower. Each is cleared by its tool's own command.
- Tier `heavy` (`-a` adds it): `mole` (`mo clean`, macOS only), last.
- One step alone: `bake tidy -n --include <step>`. `--include` without `-n` adds the step to the tier.
- `--check` removes nothing. A Stray step lists its Strays and fails on any (not run in CI). A cache step shows its tool's own preview (Homebrew, Go, Mole, which takes minutes) or, when the tool has none, the command, and does not fail because a cache exists.
- `by-hand` removes nothing, judges nothing and never fails, with or without `--check`. It counts git worktrees, local branches, Rust `target` folders, Docker images and unused Docker volumes, lists the scratch folders with their age, and says whether there is a cargo registry. It measures no sizes, to stay fast.
- Sudo, apps, unknown `~/.local/bin` files, copies of a mise tool, never-expiring signing keys and GitHub SSH keys (git uses HTTPS, so every one is a Stray) are only named.
- Skills: a broken link in the skill library, `~/.agents/skills` or `~/.claude/skills`, an undeclared one in the library or `~/.claude/skills`, and a user-level link Apply made for a skill that is not on the user-level list, is removed; an undeclared folder in any of the three and a leftover `~/.apm` are only named (declared means in the bakebook or deployed by the lock).
- Keep lists: `src/lib/keep.toml`, private's `src/lib/keep.toml` for anything that says who or where, and the role's `keep.<role>.toml` in private's `src/lib/` for what only some machines have.

## What Apply, Setup and Update remove

Apply removes only skill links: a broken one, one in the skill library or `~/.claude/skills` naming an undeclared skill, or a user-level one for a skill that is not on the user-level list (not on a Keep list), and the library link of a Tool skill whose folder is gone, never a folder. In a repo, Apply also removes a skill link it recorded once the repo link list drops the skill or the repo, if the link still points into the skill library, and its line in `info/exclude`; Tidy never looks inside a repo, and no Keep list applies there. Setup does the same through Apply, and also removes a Global skill its previous install deployed and the lock no longer does. Update never runs Apply. It removes such a dropped Global skill too, plus old versions and caches it replaced. Setup and Update also delete this machine's stale GitHub GPG keys without asking, and offer to delete other machines' expired ones (ADR 0003).
