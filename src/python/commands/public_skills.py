from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core.skills import Skill


class PublicSkillsMixin(GlobalSkillsMixin):
    """Global skills anyone may see; anything that says who or where goes in the private companion."""

    def _get_global_skills(self) -> set[Skill]:
        # the whole package: every skill its .claude-plugin/plugin.json lists
        return super()._get_global_skills() | {Skill("mattpocock/skills#>=1.3.0")}
