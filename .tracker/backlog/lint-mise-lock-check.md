# `bake lint` misses a `mise.lock` entry that CI's `--locked` install refuses

Status: needs-triage

`mise lock` and `mise upgrade` only warn when the release-age rule refuses a dependency graph, then leave the entry without its `uv` line. CI's mise install refuses that entry. Seen 2026-12-22 and 2026-12-23.

## Proposed fix

Run `mise lock --check` as a step of `bake lint`. With `MISE_OFFLINE=1` it exited 0 on a good lock (mise 2026.12.16, 2026-12-26).

## Acceptance

- [ ] The step fails on a lock entry with its `uv` line removed, with no network
- [ ] The step keeps `bake lint` under 10 s
