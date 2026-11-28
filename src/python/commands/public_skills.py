from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core.skills import Level, Skill


class PublicSkillsMixin(GlobalSkillsMixin):
    """Global skills anyone may see; anything that says who or where goes in the private companion."""

    def _get_global_skills(self) -> set[Skill]:
        return super()._get_global_skills() | {
            Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0", Level.SHOWN),
        }
