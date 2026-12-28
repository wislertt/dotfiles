# The first commit of a merge failed in the lint hook

Label: Automated checks

`bake lint` failed at `managed-content-drift` on a merge commit and passed on the rerun; not reproduced. The retry with `git commit --no-edit` dropped the co-author trailer. Possible fix: reproduce it, and retry with the full message.

Seen: 2026-12-19
