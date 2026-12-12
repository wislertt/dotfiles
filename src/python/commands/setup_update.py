import os
import shutil
from functools import partial
from pathlib import Path

import typer
from bake import Context, console
from bakelib import (
    SetupDevStep,
    SetupDevSteps,
    SubmodulesSpace,
    UpdateStep,
    UpdateSteps,
)

from src.python.commands.apply import ApplyMixin
from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.commands.machine import MachineMixin
from src.python.commands.macos_settings import MacosSettingsMixin
from src.python.core import brewfiles, repo, signing


def _git(ctx: Context, path: Path, *args: str) -> str:
    return ctx.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        stream=False,
        echo=False,
        check=False,
    ).stdout.strip()


def _brew_env() -> dict[str, str]:
    """Lets a cask's sudo ask in a dialog, since bake runs it without a terminal, and adopts an app already installed."""
    env: dict[str, str] = {}
    if not os.environ.get("SUDO_ASKPASS"):
        env["SUDO_ASKPASS"] = str(repo.ROOT / "src/lib/sudo-askpass")
    opts = os.environ.get("HOMEBREW_CASK_OPTS", "").split()
    env["HOMEBREW_CASK_OPTS"] = " ".join(
        opts if "--adopt" in opts else [*opts, "--adopt"]
    )
    return env


class SetupUpdateMixin(
    ApplyMixin, MacosSettingsMixin, GlobalSkillsMixin, MachineMixin, SubmodulesSpace
):
    def _brew_bundle(self, verb: str) -> None:
        if self.ctx.platform != "macos":
            return
        found = brewfiles.paths(repo.ROOT, self._roles())
        if found and not shutil.which("brew"):
            raise SystemExit(
                "Homebrew is not installed, so the Brewfile apps cannot be set up"
            )
        failed = [
            brewfile
            for brewfile in found
            if self.ctx.run(
                ["brew", "bundle", verb, "--file", str(brewfile)],
                env=_brew_env(),
                check=False,
            ).returncode
        ]
        if failed:
            raise SystemExit(
                "brew bundle failed for "
                + ", ".join(str(f.relative_to(repo.ROOT)) for f in failed)
            )

    def _brew_cleanup(self) -> None:
        if self.ctx.platform == "macos" and shutil.which("brew"):
            self.ctx.run(["brew", "cleanup"])

    def _private_work_in_progress(self) -> str | None:
        private = repo.ROOT / "private"
        if not (private / ".git").exists():
            return None
        if _git(self.ctx, private, "status", "--porcelain"):
            return "uncommitted changes"
        branch = _git(self.ctx, private, "symbolic-ref", "--quiet", "--short", "HEAD")
        if branch and branch != "main":
            return f"branch {branch} checked out"
        ahead = _git(self.ctx, private, "rev-list", "--count", "origin/main..HEAD")
        if ahead not in ("", "0"):
            return f"{ahead} commits not on origin/main"
        return None

    def _sync_submodules(self, frozen: bool = False) -> None:
        # a sync detaches private at the pinned commit, which strands work in progress there
        if reason := self._private_work_in_progress():
            console.warning(f"Skipping submodule sync, private/ has {reason}")
            return
        # the public repo must work alone, so an unreachable private companion is not fatal
        try:
            super()._sync_submodules(frozen=frozen)
        except typer.Exit:
            console.warning(
                "Private companion not available, continuing with public only"
            )

    def _install_mise_tools(self) -> None:
        # bakelib's ends with `mise upgrade`, which belongs to Update
        self._add_mise_tools()
        self.ctx.run(["mise", "install"])
        self.ctx.run(["mise", "doctor"])
        self.ctx.run(["mise", "list", "--local"])

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        steps = super()._get_setup_dev_steps(**options)
        # bakelib's brew steps run a blanket `brew upgrade`, and Homebrew holds only the Brewfiles;
        # `uv python upgrade` belongs to Update
        steps.remove(
            "brew-update", "brew-upgrade", "brew-cleanup", "mise", "uv-python-upgrade"
        )
        platform = partial(SetupDevStep, tier="platform", at="platform")
        project = partial(SetupDevStep, at="project")
        return steps.add(
            {
                "brew-bundle": platform(
                    lambda: self._brew_bundle("install"), machine_lock="brew"
                ),
                "macos-settings": platform(self._macos_settings),
                # after mise tools so apm exists, before Apply so its links have targets
                "global-skills": project(self._install_global_skills),
                # before the key, so the assert runs once the age key and token exist
                "apply": project(self._apply),
                "signing-key": project(
                    lambda: self._sync_signing_key(create=True), interactive=True
                ),
            }
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        steps = super()._get_update_steps(**options)
        steps.remove("brew-update", "brew-upgrade")
        tools = partial(UpdateStep, tier="tools", at="tools")
        return steps.add(
            {
                "brew-bundle": UpdateStep(
                    lambda: self._brew_bundle("upgrade"),
                    tier="platform",
                    at="platform",
                    machine_lock="brew",
                ),
                "macos-settings": UpdateStep(
                    self._macos_settings, tier="platform", at="platform"
                ),
                # bake runs it without a terminal
                "mise-prune": tools(lambda: self.ctx.run(["mise", "prune", "--yes"])),
                "uv-cache-prune": tools(lambda: self.ctx.run(["uv", "cache", "prune"])),
                # after the tool upgrades, so the newest apm moves the pins
                "global-skills": UpdateStep(self._update_global_skills, at="project"),
                "signing-key": UpdateStep(
                    lambda: self._sync_signing_key(create=False),
                    at="project",
                    interactive=True,
                ),
            }
        ).replace("brew-cleanup", run=self._brew_cleanup, after="brew-bundle")

    def _get_mise_tools(self) -> set[str]:
        return {
            *super()._get_mise_tools(),
            "bitwarden-secrets-manager",
            "jq",
            "shellcheck",
        }

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["bws"] = None  # fnox shells out to it for every Bitwarden secret
        tools["jq"] = None
        tools["shellcheck"] = None
        return tools

    def _sync_signing_key(self, *, create: bool) -> None:
        if self.ctx.dry_run:
            return
        name = self._name_this_machine() if create else self._machine_name()
        signing.SigningKey.for_this_machine(self.ctx, name).sync(create=create)
