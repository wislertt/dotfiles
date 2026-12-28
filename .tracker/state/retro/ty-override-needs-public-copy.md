# A ty override in `private/pyproject.toml` has no effect on public's lint

Label: Automated checks

Public's `bake lint` runs `ty` over `private/` with public's `pyproject.toml`, which needs its own copy of the override. Possible fix: a line in `CODING_STANDARDS.md` or `docs/reference/layout.md`.

Seen: 2026-12-22
