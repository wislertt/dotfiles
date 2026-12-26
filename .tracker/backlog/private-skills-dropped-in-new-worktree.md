# `bake update` or `setup-dev` with `private/` empty at start can drop the private Global skills

Status: needs-triage

Unproven: found by reading the code, never run. It can lose files, so the first step is to reproduce it in a scratch copy with a throwaway `HOME`, not on this machine's skill library.

## The path

1. `src/python/bakefile.py` picks the public or private skills mixin at import. In a new worktree `private/` is empty, so it picks `PublicSkillsMixin`.
2. The submodule step then fills `private/` in the same run.
3. `_private_apm_home()` in `src/python/commands/global_skills.py` looks at run time, so it now returns `private/src/lib/apm`.
4. `write_manifest` rewrites that manifest with the public skills only, and the private Global skills drop out of the machine-wide skill library.

## Proposed fix

Stop the `global-skills` step when `private/` exists but the public mixin is loaded.

## Acceptance

- [ ] Reproduced in a scratch copy, or shown not to happen
- [ ] A test fails with the guard removed
