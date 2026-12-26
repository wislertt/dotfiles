# The commit hook lints the whole tree, untracked files included

Label: Automated checks

The pre-commit `lint` hook runs ty over every file, so a test for code not yet staged fails a commit that splits core from command. Possible fix: lint an export of the index, or document one split procedure.

Seen: 2026-12-15
Seen: 2026-12-15
