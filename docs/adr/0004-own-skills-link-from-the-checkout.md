# Own skills link from the checkout

The link target is superseded by ADR 0006: Apply now links an Own skill into the skill library, and `~/.agents/skills` links to the library.

A Global Own skill is declared by name (`OwnSkill`), never installed. Apply links `~/.agents/skills/<name>` to `private/src/skills/<name>` in the checkout, then links it for Claude Code like any other skill. The installer's manifest and lock hold only skills from a source, so an Own skill has no pin of its own: the submodule commit pins it, as it pins every other private dotfile.

This replaces trial skills, which linked an Own skill from the checkout only until it was promoted to install from the companion's `main`. Promotion put every later edit back behind a commit, a push and an Update, and the trial state needed a flag, a lint warning, a Stray kind and a promote step. A dotfiles repo edits its files in place; its skills should work the same way.

Consequences:

- An edit to an Own skill takes effect at once, with no Update.
- A machine without the private companion has no Own skills, as it already had none.
- Lint fails on an Own skill with no `SKILL.md` in the checkout, and on a name declared more than once (with a source, as a Tool skill or as an Own skill).
- Setup still removes a copy the installer once deployed under an Own skill's name, so Apply can link it; it never removes the link.
- Another repo that wants an Own skill as a Repo skill still installs it from the companion like an Upstream skill.

Alternatives rejected:

- Keep trial skills: the edit loop after promotion is the cost the flag existed to avoid.
