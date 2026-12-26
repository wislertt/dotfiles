# The apm command's shape is pinned in two test files

Label: Coding standards

`_apm_args` in `test_global_skills.py` and `_audit` in `test_global_skills_assert.py` both lock the shape of `apm_command`. Possible fix: a shared helper.

Seen: 2026-12-21
