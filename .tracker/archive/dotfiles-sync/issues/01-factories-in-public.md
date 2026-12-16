# 01: Factories in public

Status: resolved

Blocked by: None (can start immediately)

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 44, 47-50).

**What to build:** public moves to the latest bakefile and adopts `BaseFactory` and `LocalMarkdownTrackerFactory`, so it has the standard Steering files and tracker layout, and `bake lint` checks them.

- [x] Public on the latest bakefile release
- [x] The bakebook adds `LocalMarkdownTrackerFactory` and `BaseFactory`; `ZervFlowFactory` is not adopted, and the hand-written CI and CD stay
- [x] `AGENTS.md` is under the Factory budget: rules and pointers stay, and the reference detail (layout and commands, the Four times detail, the Tidy rules) moves to linked docs
- [x] The existing tracker folders are sorted into active, backlog or archive by status, and the moves are shown to the owner before they are made
- [x] Takeover of the existing agents docs keeps the repo's hand-written conventions
- [x] `bake lint` passes

## Comments

- 2026-12-15: Done on bakefile 0.0.113. AGENTS.md is 4,538 characters (budget 6,000): the intro, four pointers and the Four homes, secrets, bake verbs and conduct rules stay; the layout, Four times detail and Tidy rules moved to `docs/reference/layout.md`, `docs/reference/four-times.md` and `docs/reference/tidy.md`, and the GitHub issue conventions the old `docs/agents/issue-tracker.md` held moved to `docs/agents/github-issues.md`. Owner-approved tracker moves: `enhancements` to `active/`, `initialization` to `archive/` with tickets 01-07 resolved. Private paths in the moved docs are written as "private's `src/...`", so the steering dead-path check passes in a checkout without the submodule (as in CI).
- 2026-12-15, follow-up: the owner dropped `docs/agents/github-issues.md` (the Factory's `docs/agents/issue-tracker.md` is the one tracker doc) and the house-style dash rule from `CODING_STANDARDS.md` (`docs/agents/pstack/unslop.md` rule 13 covers it).
