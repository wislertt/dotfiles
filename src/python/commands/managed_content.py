from bakelib import SecurityGitHubActionsSpace
from bakelib.managed_content import ManagedFile

SECURITY_WORKFLOW = ".github/workflows/security.yml"

CONTRIBUTING_WORKFLOW = """\
- Each machine commits dotfiles work to its Working branch, `working-<machine tag>`, in both repos: `bake -g commit` from any directory, with `--push` to back it up.
- A new worktree has an empty `private/`. Fill it before any `bake update` or `bake setup-dev` there: one that starts with it empty can drop the private Global skills. Run `git submodule update --init private`; when the pinned commit is not pushed, fetch it from the main checkout: `git -c protocol.file.allow=always -c submodule.private.url=<main checkout>/private submodule update --init private`, then point its `origin` back at GitHub, so a later push does not land in the main checkout: `git -C private remote set-url origin https://github.com/wislertt/dotfiles-private.git`.
- Then, in the new worktree, run `uv sync --all-extras --all-groups --frozen`, and set `MISE_TRUSTED_CONFIG_PATHS=<worktree>:<worktree>/private` on `bake` and `git commit`, which trusts its mise configs without writing trust state.
- `bake -g sync-status` shows where both repos stand against origin/main and the next step.
- `/sync-dotfiles` runs Sync: it squash merges the working branch into local main, private first, runs `bake lint` and the unit tests, pushes main, repoints public at the new private main, lands public the same way, brings main back to this machine (`bake apply`, and a note when `bake setup-dev` is needed) and watches both CD runs. With nothing to land, it only brings main back.
- A change only CI can check (CI workflows, bootstrap, anything only Linux CI runs) lands through a PR instead, public first: Sync opens each PR as a draft, waits for CI, marks it ready and squash merges it, then bumps public's pointer and finishes as a local landing does. A failing check stops it with the PR open, and the next `/sync-dotfiles` resumes it. `/sync-dotfiles pr` or `local` overrides the choice. Why work lands locally by default: [docs/adr/0005-work-lands-locally-by-default.md](./docs/adr/0005-work-lands-locally-by-default.md)."""


class ManagedContentMixin(SecurityGitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        # TODO: add name: to trivy-scan in bakefile's security.yml template, then drop this detach
        return {**files, SECURITY_WORKFLOW: files[SECURITY_WORKFLOW].detach()}

    def _get_contributing_workflow(self) -> str | None:
        return CONTRIBUTING_WORKFLOW
