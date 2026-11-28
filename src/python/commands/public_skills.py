from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core.skills import Level, Skill

MATTPOCOCK = "mattpocock/skills/skills"
MATTPOCOCK_PIN = "^1.3.0"


def _mattpocock(path: str, level: Level) -> Skill:
    return Skill(f"{MATTPOCOCK}/{path}#{MATTPOCOCK_PIN}", level)


class PublicSkillsMixin(GlobalSkillsMixin):
    """Global skills anyone may see; anything that says who or where goes in the private companion."""

    def _get_global_skills(self) -> set[Skill]:
        return super()._get_global_skills() | {
            _mattpocock("engineering/code-review", Level.SHOWN),
            _mattpocock("engineering/codebase-design", Level.SHOWN),
            _mattpocock("engineering/diagnosing-bugs", Level.SHOWN),
            _mattpocock("engineering/domain-modeling", Level.SHOWN),
            _mattpocock("engineering/pr", Level.SHOWN),
            _mattpocock("engineering/prototype", Level.SHOWN),
            _mattpocock("engineering/research", Level.SHOWN),
            _mattpocock("engineering/tdd", Level.SHOWN),
            _mattpocock("productivity/grilling", Level.SHOWN),
            _mattpocock("productivity/writing-for-agents", Level.SHOWN),
            _mattpocock("engineering/ask-matt", Level.USER_ONLY),
            _mattpocock("engineering/grill-with-docs", Level.USER_ONLY),
            _mattpocock("engineering/implement", Level.USER_ONLY),
            _mattpocock("engineering/implement-spec", Level.USER_ONLY),
            _mattpocock("engineering/retro", Level.USER_ONLY),
            _mattpocock("engineering/setup-matt-pocock-skills", Level.USER_ONLY),
            _mattpocock("engineering/to-spec", Level.USER_ONLY),
            _mattpocock("engineering/to-tickets", Level.USER_ONLY),
            _mattpocock("engineering/wayfinder", Level.USER_ONLY),
            _mattpocock("productivity/grill-me", Level.USER_ONLY),
            _mattpocock("productivity/handoff", Level.USER_ONLY),
        }
