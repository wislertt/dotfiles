from pathlib import Path
from typing import Annotated
from unittest.mock import patch

import typer
from bake import command, console
from bakelib import FnoxSpace
from bakelib.refreshable_cache.fnox import run_fnox, seed_secret_in_env
from bakelib.spaces.misc import fnox as fnox_space

from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.commands.macos_settings import MacosSettingsMixin
from src.python.commands.secrets import SECRET_KEYS
from src.python.core import claude_settings, repo


class ApplyMixin(MacosSettingsMixin, GlobalSkillsMixin, FnoxSpace[str | None]):
    @command()
    def apply(
        self,
        force: Annotated[
            bool,
            typer.Option(
                help="Let the dotfiles win: overwrite conflicting files and reset Claude Code's permission and hook lists to ours"
            ),
        ] = False,
    ) -> None:
        """Link dotfiles into ~ with mise (never overwrites a regular file unless --force), enforce the macOS settings scripts, then assert use-time needs"""
        self._apply(force=force)

    def _apply(self, force: bool = False) -> None:
        # before mise: its permissions and hooks merges read what this renders
        self._render_claude_settings(force=force)
        self._run_mise_dotfiles_apply(force=force)
        self._link_global_skills()
        # settings are enforced, not run once: a value the app or the user reverted is repaired here
        self._macos_settings()
        self._assert_dotfiles_readiness()

    def _render_claude_settings(self, force: bool) -> None:
        if self.ctx.dry_run:
            return
        for key in claude_settings.KEYS:
            source = (
                repo.ROOT
                / "private"
                / "src"
                / "merge"
                / ".claude"
                / f"settings.{key}.json"
            )
            try:
                claude_settings.render(
                    key,
                    source,
                    Path.home() / ".claude" / "settings.json",
                    claude_settings.rendered(key),
                    force=force,
                )
            except ValueError as e:
                console.error(f"{e}; fix or remove it, then rerun `bake apply`")
                raise SystemExit(1) from e

    def _run_mise_dotfiles_apply(self, force: bool = False) -> None:
        # Without --force a conflicting regular file makes mise exit non-zero; with it, bake can't answer mise's prompt
        cmd = ["mise", "dotfiles", "apply", *(["--force", "--yes"] if force else [])]
        if (repo.ROOT / "private" / "src").is_dir():
            cmd[1:1] = ["-E", "private"]
        # captured because bake's nested runner hides mise's output, which names the files it refused
        result = self.ctx.run(cmd, check=False, capture_output=True)
        if result.returncode != 0:
            output = "\n".join(
                part for part in (result.stdout.strip(), result.stderr.strip()) if part
            )
            if output:
                console.error(output)
            console.error(
                "Apply failed. Move or delete each unmanaged file named above, then rerun "
                "`bake apply`. To overwrite on purpose, run `bake apply --force`."
            )
            raise SystemExit(1)

    def _assert_dotfiles_readiness(self) -> None:
        # Read-only: reports names only, never values, and writes nothing
        failures = self._bakelib_assert_failures()
        if not failures:
            failures = self._unresolved_secret_failures()
        failures += self._global_skills_failures()
        if failures:
            for failure in failures:
                console.error(failure)
            console.error("Assert failed")
            raise SystemExit(1)
        console.success("Assert passed")

    def _bakelib_assert_failures(self) -> list[str]:
        # bakelib's age-key assert only prints, so collect what it reports
        failures: list[str] = []
        with (
            patch.object(fnox_space.console, "error", side_effect=failures.append),
            patch.object(fnox_space.console, "cmd"),
        ):
            self._assert_age_key()
        vault = self.vault()
        failures += [
            f"seed secret {name} not set"
            for name in self.fnox_seed_secrets
            if not (seed_secret_in_env(name) or vault.has_value(name))
        ]
        return failures

    def _unresolved_secret_failures(self) -> list[str]:
        return [
            f"secret {key} does not resolve"
            for key in SECRET_KEYS
            if not self._secret_resolves(key)
        ]

    def _secret_resolves(self, key: str) -> bool:
        if self.vault().has_value(key):
            return True
        # not cached yet (fresh Mac): ask fnox directly, which does not write the cache
        return run_fnox(["--no-daemon", "get", key]).returncode == 0
