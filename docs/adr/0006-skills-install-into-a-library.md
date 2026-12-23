# Global skills install into a library no agent scans

Supersedes ADR 0004's link target.

Setup installs every Upstream skill into the skill library, `$XDG_DATA_HOME/dotfiles/skill-library/.agents/skills` (default under `~/.local/share`), and Apply links each Own skill there from the private checkout. ADR 0004's rule is unchanged (an Own skill is declared by name and linked, never installed); only its link target moves from `~/.agents/skills` to the library. Apply then links each library skill into `~/.agents/skills` and on to `~/.claude/skills`, so every agent still sees every Global skill.

`~/.agents/skills` is the folder Codex and the Agent Skills convention scan, so a skill installed there is in every session of every agent. agent-home's placement manifest (spec skill-placement) will give each skill only to the sessions that use it; that needs one folder that holds them all and that no agent reads. apm has no install target for that, so Setup runs it with `HOME` set to the library's parent, which deploys to `<that home>/.agents/skills`.

Consequences:

- A Tool skill (installed by its tool, Orca's into `~/.agents/skills`) gets a link in the library to its tool's folder while that folder exists, so the library names every Global skill.
- Setup moves a skill an earlier install put in `~/.agents/skills` by installing it into the library and deleting the old copy. Apply before that Setup keeps the old copies, warns once, and the Assert fails until Setup runs.
- The Assert and Tidy treat the library as declared, like `~/.claude/skills`: a broken link or a link to an undeclared skill there is removed, an undeclared folder is named.
- A skill dropped from the lock leaves the library, `~/.agents/skills` and `~/.claude/skills` on the next Setup.
- Reverting to links straight from `~/.agents/skills` needs only the revert and an Apply: the library and its links stay harmless, and the next Setup installs into `~/.agents/skills` again.

Alternatives rejected:

- A folder under `~/.agents`: Codex reads `~/.agents/skills` only, but the Agent Skills convention may widen, and an XDG data folder is where installed data belongs.
- Symlinking the whole library in place of `~/.agents/skills`: Orca writes its own skills there, and ticket 04 needs per-skill links to shrink user level to the manifest's group.

## Amendment: user level holds only the user group

Superseded by ADR 0007.

Apply now links into `~/.agents/skills` (and on to `~/.claude/skills`) only the skills in the `user` group of agent-home's placement manifest, whose path the private companion names, and removes the user-level links Apply made for every other library skill; the library entries and the skills' sources stay. The Assert checks the user-level links of the user group only, and fails on anything at user level under the name of a skill outside it. With the manifest missing (agent-home not cloned yet), unreadable or without a `[skills]` section, Apply links no skill at user level, removes no user-level link, skips the Assert's user-level checks and warns once; a `[skills]` section with no `user` line is an empty group, so Apply removes every user-level link it made; with no path named (the public repo alone), it links every library skill as before. Orca's Tool skills stay at user level, where Orca links them itself. Reverting this amendment's commit and running `bake apply` brings every skill back to user level.
