# 02: Factories in private

Status: resolved

Blocked by: None (can start immediately)

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 45-47, 50).

**What to build:** the private companion moves to the latest bakefile and adopts the same Factories. Private-only tickets and terms then have a tracked home, placed by the Four homes test.

- [x] Private on the latest bakefile release
- [x] The private bakebook adds `LocalMarkdownTrackerFactory` and `BaseFactory`
- [x] The existing tracker folders (including the agent-skills and claude-settings ones) are sorted into active, backlog or archive by status, and the moves are shown to the owner before they are made
- [x] Private has its own glossary for terms that only make sense privately, and its glossary map points to public's glossary too
- [x] Nothing that says who or where is moved into public
- [x] `bake lint` passes in private

## Comments

2026-12-15: Done on private `working` (`6ea5eac..be53813`, from branch `ticket-02-private-factories`). Private moved to bakefile 0.0.113 and its bakebook adds `LocalMarkdownTrackerFactory` and `BaseFactory`. The owner approved the tracker moves before they were made: `agent-skills` moved to `active/` (ticket 11 is still ready-for-human), `claude-settings` moved to `archive/` with its one relative link fixed, and `backlog/secret-rotation.md` stays. The old `AGENTS.md` text was split into the Factory's intro and rules blocks, and the joint-change procedure moved to `docs/reference/joint-change.md`. Private's `GLOSSARY.md` holds Joint change and Work identity, and `GLOSSARY-MAP.md` lists it and links to public's glossary. Public was not edited. `bake lint` passes in the private submodule checkout.
