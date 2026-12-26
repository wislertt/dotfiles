# Tidy and Keep lists

`bake tidy` removes every Stray it can with the manager that owns it, without asking (expired GitHub signing keys included, and Rust toolchains other than `stable`, `beta` and `nightly` that no repo under `src/lib/tidy.toml`'s `repos` pins at its root), and names the rest.

- `--check` removes nothing and fails on any Stray (not run in CI).
- `--caches` also clears Docker images and build cache (volumes only with `--volumes`), the whole uv cache and, on macOS, `mo clean`.
- Sudo, apps, unknown `~/.local/bin` files, copies of a mise tool, never-expiring signing keys and GitHub SSH keys (git uses HTTPS, so every one is a Stray) are only named.
- Skills: a broken link in the skill library, `~/.agents/skills` or `~/.claude/skills`, an undeclared one in the library or `~/.claude/skills`, and a user-level link Apply made for a skill that is not on the user-level list, is removed; an undeclared folder in any of the three and a leftover `~/.apm` are only named (declared means in the bakebook or deployed by the lock).
- Keep lists: `src/lib/keep.toml`, private's `src/lib/keep.toml` for anything that says who or where, and the role's `keep.<role>.toml` in private's `src/lib/` for what only some machines have.

## What Apply, Setup and Update remove

Apply removes only skill links: a broken one, one in the skill library or `~/.claude/skills` naming an undeclared skill, or a user-level one for a skill that is not on the user-level list (not on a Keep list), and the library link of a Tool skill whose folder is gone, never a folder. In a repo, Apply also removes a skill link it recorded once the repo link list drops the skill or the repo, if the link still points into the skill library, and its line in `info/exclude`; Tidy never looks inside a repo, and no Keep list applies there. Setup does the same through Apply, and also removes a Global skill its previous install deployed and the lock no longer does. Update never runs Apply. It removes such a dropped Global skill too, plus old versions and caches it replaced. Setup and Update also delete this machine's stale GitHub GPG keys without asking, and offer to delete other machines' expired ones (ADR 0003).
