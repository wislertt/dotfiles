# 03: Public CI and versioning

Status: resolved

Blocked by: None (can start immediately)

Spec: `.tracker/archive/initialization/spec.md`.

**What to build:** Every pull request to the public repo is linted and scanned in CI by the same commands the owner runs locally, titles are checked, and a merge to `main` produces a version and tags. The shape follows the bakefile repo's workflows, without any publish step.

- [x] A pre-commit and lint workflow runs the tool-manager install, then the repo's `bake lint` (plus pre-commit), on pull requests
- [x] A security workflow runs a vulnerability scan and a secret scan over history, on push and daily
- [x] A pull request title check enforces conventional commits
- [x] A CD workflow runs semantic-release and creates version tags and release notes on `main`, with no publish step
- [x] Every action is pinned by commit SHA with its version in a trailing comment, and every workflow sets minimal permissions
- [x] A CI orchestration workflow calls the pieces the way the bakefile repo's does
- [x] All workflows pass on a pull request for this branch
