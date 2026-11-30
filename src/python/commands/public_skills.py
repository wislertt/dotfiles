from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core.skills import Skill

MATTPOCOCK = "mattpocock/skills/skills"
MATTPOCOCK_PIN = "^1.3.0"


def _mattpocock(path: str) -> Skill:
    return Skill(f"{MATTPOCOCK}/{path}#{MATTPOCOCK_PIN}")


class PublicSkillsMixin(GlobalSkillsMixin):
    """Global skills anyone may see; anything that says who or where goes in the private companion."""

    def _get_global_skills(self) -> set[Skill]:
        return super()._get_global_skills() | {
            _mattpocock("engineering/ask-matt"),
            _mattpocock("engineering/code-review"),
            _mattpocock("engineering/codebase-design"),
            _mattpocock("engineering/diagnosing-bugs"),
            _mattpocock("engineering/domain-modeling"),
            _mattpocock("engineering/grill-with-docs"),
            _mattpocock("engineering/implement"),
            _mattpocock("engineering/implement-spec"),
            _mattpocock("engineering/pr"),
            _mattpocock("engineering/prototype"),
            _mattpocock("engineering/research"),
            _mattpocock("engineering/retro"),
            _mattpocock("engineering/setup-matt-pocock-skills"),
            _mattpocock("engineering/tdd"),
            _mattpocock("engineering/to-spec"),
            _mattpocock("engineering/to-tickets"),
            _mattpocock("engineering/wayfinder"),
            _mattpocock("productivity/grill-me"),
            _mattpocock("productivity/grilling"),
            _mattpocock("productivity/handoff"),
            _mattpocock("productivity/writing-for-agents"),
        }
