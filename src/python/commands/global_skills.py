from pathlib import Path

from bake import console
from bakelib import BaseSpace

from src.python.core import skills
from src.python.core import tidy as tidy_core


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

    def _apm_home(self) -> Path:
        return skills.disposable_apm_home()

    def _install_global_skills(self) -> None:
        console.start("Installing Global skills")
        apm_home = self._apm_home()
        if not self.ctx.dry_run:
            skills.write_manifest(apm_home, self._get_global_skills())
        # the manifest holds the target; a --target here would leave its others uninstalled
        self.ctx.run(["apm", "install", "-g"], env={"APM_HOME": str(apm_home)})

    def _link_global_skills(self) -> None:
        if self.ctx.dry_run:
            return
        home = Path.home()
        for skill in sorted(self._get_global_skills(), key=lambda s: s.name):
            if not skills.link_for_claude(home, skill.name):
                console.warning(
                    f"Not linking skill {skill.name}: ~/.claude/skills/{skill.name} is something else"
                )

    def _render_skill_levels(self) -> None:
        if self.ctx.dry_run:
            return
        rendering = skills.write_claude_levels(Path.home(), self._get_global_skills())
        for name in rendering.downgraded:
            console.warning(
                f"Skill {name} is Shown in {skills.CLAUDE.name}: it can't express its level"
            )

    def _lint_fast(self) -> None:
        super()._lint_fast()
        self._lint_skill_levels()

    def _lint_skill_levels(self) -> None:
        if off := skills.off_on_their_own(self._get_global_skills()):
            raise SystemExit(
                f"Off only for a skill inside a package that can't be split (off_inside): {', '.join(off)}"
            )

    def _skill_strays(self, kept: set[str]) -> list[tidy_core.Stray]:
        # apm can't see Strays at user scope, so the folders are compared here
        apm_home = self._apm_home()
        declared = {s.name for s in self._get_global_skills()} | skills.deployed_skills(
            apm_home / skills.LOCK_FILE
        )
        return tidy_core.skill_strays(Path.home(), declared, kept, apm_home)
