# 06: `dotfiles-sync`: bring main back

Status: ready-for-agent

Blocked by: 05

Spec: `.tracker/active/dotfiles-sync/spec.md` (stories 39-40).

**What to build:** when another machine has landed work, Sync brings it to this machine, so every machine converges.

- [ ] Main is fast-forwarded and this machine's working branch rebased onto it, which is safe because its own commits have not landed
- [ ] The submodule is updated and `bake apply` runs
- [ ] The skill reports when mise tools or a Brewfile changed and `bake setup-dev` is needed, without running it
- [ ] Works when there is nothing to land, as a plain pull
- [ ] Checked by a real run after another machine has landed work, recorded under Comments
