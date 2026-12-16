import shutil
from pathlib import Path

from bakelib import BaseSpace

from src.python.core.signing import GH_TOKEN_VARS


class GitMixin(BaseSpace):
    def _git(self, path: Path, *args: str, check: bool = False) -> str:
        """Git's stdout in one repo, quietly; "" when it fails and check is off."""
        return self.ctx.run(
            ["git", "-C", str(path), *args],
            capture_output=True,
            stream=False,
            echo=False,
            check=check,
        ).stdout

    def _branch(self, path: Path) -> str | None:
        """The checked-out branch, None when HEAD is detached."""
        return (
            self._git(path, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
            or None
        )

    def _gh(self, path: Path, *args: str) -> str | None:
        """gh's stdout in one repo, quietly; None when it fails or is not installed."""
        if shutil.which("gh") is None:
            return None
        # the stored gh login, like the Signing key's upload; bake's pty would colour the JSON
        done = self.ctx.run(
            ["gh", *args],
            cwd=path,
            env={**dict.fromkeys(GH_TOKEN_VARS), "NO_COLOR": "1"},
            capture_output=True,
            stream=False,
            echo=False,
            check=False,
        )
        return None if done.returncode else done.stdout
