# No doc names what writes `.mise/locks`

Label: Stale steering

`mise install` writes `.mise/locks/<backend>/<version>/`, and finding that took reading `mise lock` output and testing. Possible fix: one line naming it.

Seen: 2026-12-19
Seen: 2026-12-19
