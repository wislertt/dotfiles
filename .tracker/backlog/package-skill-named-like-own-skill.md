# A Skill package that ships a skill named like an Own skill breaks apm, or deletes files through the Own link

Status: needs-triage

Unproven here: seen on apm 0.40.3 and 0.42.0 (2026-12-16), not retested. It can lose files, so the first step is to reproduce it in a scratch copy with a throwaway `HOME` and a scratch Own skill folder.

## What was seen

- `apm install -g` and `apm update -g --yes` exit 1 ("conflicts with unmanaged file") when the library's Own link holds files that differ from the package's, and no Global skill moves until the clash is resolved.
- On apm 0.40.3, when `apm.lock.yaml` already lists the skill and a later version drops it, `apm update` deletes the files it finds unedited through the link, inside the private checkout.
- `_lint_skills_declared_once` in `src/python/commands/global_skills.py` skips Skill packages, so lint does not report the clash.

## Proposed fix

Check the names the lock deploys against the Own skills, in that lint and before the apm update.

## Acceptance

- [ ] Reproduced in a scratch copy, or shown gone on the current apm
- [ ] A test fails with the check removed
