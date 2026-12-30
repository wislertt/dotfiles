import re
from pathlib import Path
from typing import Annotated
from unittest.mock import patch

import typer
from bake import PLAIN_OUTPUT_ENV, command, console
from bakelib import FnoxSpace
from bakelib.refreshable_cache import SecretError
from bakelib.refreshable_cache.fnox import seed_secret_in_env
from bakelib.spaces.misc import fnox as fnox_space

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
        live = Path.home() / ".claude" / "settings.json"
        for key in claude_settings.KEYS:
            source = (
                repo.ROOT
                / "private"
                / "src"
                / "merge"
                / ".claude"
                / f"settings.{key}.json"
            )
            out = claude_settings.rendered(key)
            try:
                if self.ctx.dry_run:
                    console.info(
                        claude_settings.preview(key, source, live, out, force=force)
                    )
                else:
                    claude_settings.render(key, source, live, out, force=force)
            except ValueError as e:
                console.error(f"{e}; fix or remove it, then rerun `bake apply`")
                raise SystemExit(1) from e

    def _run_mise_dotfiles_apply(self, force: bool = False) -> None:
        # without --force a conflicting regular file makes mise exit non-zero; --yes is a safeguard in case mise ever prompts with it
        cmd = ["mise", "dotfiles", "apply", *(["--force", "--yes"] if force else [])]
        if (repo.ROOT / "private" / "src").is_dir():
            cmd[1:1] = ["-E", "private"]
        # pipes, not a terminal: on a terminal mise asks to confirm and links nothing
        result = self.ctx.run(
            cmd,
            check=False,
            capture_output=True,
            stream=False,
            echo=self.ctx.dry_run,  # else bake prints a failure's output before we do
            env=PLAIN_OUTPUT_ENV,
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
        failures: list[str] = []
        try:
            with patch.object(fnox_space.console, "cmd"):
                self._assert_age_key()
        except SecretError as e:
            # bakelib appends how to fix it, which the assert does not say
            failures.append(e.reason.partition(" — ")[0])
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
        # not cached yet (fresh Mac): resolve_secret asks fnox and does not write the cache
        try:
            self.resolve_secret(key)
        except SecretError:
            return False
        return True
