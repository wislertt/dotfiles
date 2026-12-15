from bakelib import SecurityGitHubActionsSpace
from bakelib.managed_content import ManagedFile

SECURITY_WORKFLOW = ".github/workflows/security.yml"

CONTRIBUTING_WORKFLOW = """\
- Each machine commits dotfiles work to its Working branch, `working-<machine tag>`, in both repos: `bake -g commit` from any directory, with `--push` to back it up.
- `bake -g sync-status` shows where both repos stand against origin/main and the next step.
- `/dotfiles-sync` runs Sync: it squash merges the working branch into local main, private first, runs `bake lint` and the unit tests, pushes main, repoints public at the new private main, lands public the same way and watches both CD runs.
- A change only CI can check (CI workflows, bootstrap, anything only Linux CI runs) lands through a draft PR instead. Why work lands locally by default: [docs/adr/0005-work-lands-locally-by-default.md](./docs/adr/0005-work-lands-locally-by-default.md)."""


class ManagedContentMixin(SecurityGitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        # TODO: add name: to trivy-scan in bakefile's security.yml template, then drop this detach
        return {**files, SECURITY_WORKFLOW: files[SECURITY_WORKFLOW].detach()}

    def _get_contributing_workflow(self) -> str | None:
        return CONTRIBUTING_WORKFLOW
