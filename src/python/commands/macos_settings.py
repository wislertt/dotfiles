from bakelib import BaseSpace

from src.python.core import macos_settings as core
from src.python.core import repo


class MacosSettingsMixin(BaseSpace):
    def _macos_settings(self) -> None:
        """Runs every settings script on macOS, so each declared value holds on every Apply."""
        if self.ctx.platform != "macos":
            return
        for script in core.scripts(repo.ROOT):
            self.ctx.run(["bash", str(script)])
