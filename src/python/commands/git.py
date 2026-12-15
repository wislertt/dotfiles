from pathlib import Path

from bakelib import BaseSpace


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
