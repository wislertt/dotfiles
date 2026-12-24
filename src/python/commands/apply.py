import re
from pathlib import Path
from typing import Annotated

import typer
from bake import command, console
from bakelib import FnoxSpace
from bakelib.refreshable_cache import SecretError

from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.commands.macos_settings import MacosSettingsMixin
from src.python.commands.secrets import SECRET_KEYS
from src.python.core import claude_settings, repo


class ApplyMixin(MacosSettingsMixin, GlobalSkillsMixin, FnoxSpace):
    @command()
    def apply(
        self,
        force: Annotated[
            bool,
            typer.Option(
                help="Let the dotfiles win: overwrite conflicting files and, with the private companion, reset the Claude Code permission and hook lists we declare, dropping entries added to them"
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
        # without --force a conflicting regular file makes mise exit non-zero; --yes is a safeguard in case mise ever prompts with it
        cmd = ["mise", "dotfiles", "apply", *(["--force", "--yes"] if force else [])]
        if (repo.ROOT / "private" / "src").is_dir():
            cmd[1:1] = ["-E", "private"]
        # pipes, not bake's default PTY: on a terminal mise asks to confirm and links nothing
        result = self.ctx.run(
            cmd,
            check=False,
            capture_output=True,
            stream=False,
            echo=self.ctx.dry_run,  # else bake prints a failure's output before we do
            color=False,
        )
        output = "\n".join(
            part for part in (result.stdout.strip(), result.stderr.strip()) if part
        )
        if result.returncode != 0:
            if output:
                console.error(output)
            console.error(
                "Apply failed. Move or delete each unmanaged file named above, then rerun "
                "`bake apply`. To overwrite on purpose, run `bake apply --force`."
            )
            raise SystemExit(1)
        if re.search(r"^mise [^:\n]+: skipped\b", output, re.MULTILINE):
            console.error(output)
            console.error("Apply incomplete: mise skipped the steps named above.")
            raise SystemExit(1)
        if output:
            console.echo(output, markup=False, highlight=False)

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
        try:
            self._assert_age_key()
            seeds = self.get_seed_secrets()
        except SecretError as error:
            return [error.message]
        return [
            f"seed secret {name} not set: run `bake setup-fnox`"
            for name in self.fnox_seed_secrets
            if name not in seeds
        ]

    def _unresolved_secret_failures(self) -> list[str]:
        failures: list[str] = []
        for key in SECRET_KEYS:
            try:
                # not cached yet (fresh Mac): fetch it, which does not write the cache
                if not self.vault().has_value(key):
                    self.resolve_secret(key)
            except SecretError as error:
                failures.append(f"secret {key} does not resolve: {error.message}")
        return failures
