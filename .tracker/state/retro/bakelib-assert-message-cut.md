# The readiness Assert parses bakelib's message text

Label: Information access

`_bakelib_assert_failures` in `src/python/commands/apply.py` depends on the format of bakelib's `_assert_age_key` message. Possible fix: separate reason and fix fields in bakelib.

Seen: 2026-12-26
