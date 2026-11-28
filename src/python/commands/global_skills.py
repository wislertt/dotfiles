from pathlib import Path

import yaml
from bake import console
from bakelib import BaseSpace

from src.python.core import repo, skills


class GlobalSkillsMixin(BaseSpace):
    """Global skills: Setup installs them with apm into ~/.agents/skills, Apply links each for Claude Code."""

    def _get_mise_tools(self) -> set[str]:
        return {*super()._get_mise_tools(), "apm"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["apm"] = None
        return tools

    def _get_global_skills(self) -> set[skills.Skill]:
        return set()

    def _private_apm_home(self) -> Path | None:
        """The private companion's folder holding the committed manifest and lock, when it is checked out."""
        if not (repo.ROOT / "private" / "src").is_dir():
            return None
        return repo.ROOT / "private" / "src" / "lib" / "apm"

    def _apm_home(self) -> Path:
        return self._private_apm_home() or skills.disposable_apm_home()

    def _global_skills_drift(self, apm_home: Path) -> str | None:
        """Why the committed manifest or lock is not what the declarations generate, if it is not."""
        manifest = apm_home / skills.MANIFEST_FILE
        lock = apm_home / skills.LOCK_FILE
        generated = skills.manifest_text(self._get_global_skills())
        if not manifest.is_file() or manifest.read_text() != generated:
            return f"{manifest} differs from the declared Global skills"
        if not lock.is_file() or not skills.lock_matches(
            yaml.safe_load(generated), yaml.safe_load(lock.read_text()) or {}
        ):
            return f"{lock} does not match {manifest.name}"
        return None

    def _install_global_skills(self) -> None:
        console.start("Installing Global skills")
        private = self._private_apm_home()
        apm_home = private or skills.disposable_apm_home()
        cmd = ["apm", "install", "-g"]
        if private and not self._global_skills_drift(private):
            cmd.append("--frozen")
        elif not self.ctx.dry_run:
            skills.write_manifest(apm_home, self._get_global_skills())
        # the manifest holds the target; a --target here would leave its others uninstalled
        self.ctx.run(cmd, env={"APM_HOME": str(apm_home)})
        if private and "--frozen" not in cmd:
            console.warning(
                f"Relocked Global skills in {private.relative_to(repo.ROOT)}; commit the private repo"
            )

    def _lint_fast(self) -> None:
        super()._lint_fast()
        self._lint_global_skills()

    def _lint_global_skills(self) -> None:
        if (private := self._private_apm_home()) and (
            drift := self._global_skills_drift(private)
        ):
            raise SystemExit(f"{drift}; run `bake setup-dev`")

    def _link_global_skills(self) -> None:
        if self.ctx.dry_run:
            return
        home = Path.home()
        for skill in sorted(self._get_global_skills(), key=lambda s: s.name):
            if not skills.link_for_claude(home, skill.name):
                console.warning(
                    f"Not linking skill {skill.name}: ~/.claude/skills/{skill.name} is something else"
                )
