from bakelib import SecurityGitHubActionsSpace
from bakelib.managed_content import ManagedFile

SECURITY_WORKFLOW = ".github/workflows/security.yml"


class ManagedContentMixin(SecurityGitHubActionsSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        # TODO: add name: to trivy-scan in bakefile's security.yml template, then drop this detach
        return {**files, SECURITY_WORKFLOW: files[SECURITY_WORKFLOW].detach()}
