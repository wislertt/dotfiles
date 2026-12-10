from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core.skills import Skill

# apm deploys an Agent Plugins package only to copilot, so pstack's skills are declared one by one
PSTACK = "backnotprop/pstack/skills/{}#main"
# tdd and teach are left out: mattpocock/skills deploys skills with the same names
PSTACK_SKILLS = (
    "architect",
    "arena",
    "automate-me",
    "benchmark-checklist",
    "blast-radius",
    "bro",
    "correct",
    "create-formal-verification-skill",
    "create-verification-skill",
    "figure-it-out",
    "how",
    "in-your-own-words",
    "interrogate",
    "ketchup",
    "ketchup-video",
    "maintain-formal-verification-skill",
    "maintain-verification-skill",
    "make-bot-ui",
    "no-comments",
    "no-prose",
    "poteto-help",
    "poteto-mode",
    "principle-attack-the-premise",
    "principle-boundary-discipline",
    "principle-build-the-lever",
    "principle-encode-lessons-in-structure",
    "principle-exhaust-the-design-space",
    "principle-experience-first",
    "principle-explain-the-number",
    "principle-fix-root-causes",
    "principle-foundational-thinking",
    "principle-guard-the-context-window",
    "principle-laziness-protocol",
    "principle-make-operations-idempotent",
    "principle-migrate-callers-then-delete-legacy-apis",
    "principle-minimize-reader-load",
    "principle-model-the-domain",
    "principle-never-block-on-the-human",
    "principle-outcome-oriented-execution",
    "principle-prove-it-works",
    "principle-redesign-from-first-principles",
    "principle-separate-before-serializing-shared-state",
    "principle-sequence-verifiable-units",
    "principle-subtract-before-you-add",
    "principle-test-behavior-not-implementation",
    "principle-type-system-discipline",
    "recall",
    "reflect",
    "reframe",
    "setup-pstack",
    "sharpen",
    "show-me-your-work",
    "statechart",
    "swarm",
    "technical-writing",
    "typescript-best-practices",
    "unslop",
    "why",
)


class PublicSkillsMixin(GlobalSkillsMixin):
    """Global skills anyone may see; anything that says who or where goes in the private companion."""

    def _get_global_skills(self) -> set[Skill]:
        # the whole package: every skill its .claude-plugin/plugin.json lists
        return (
            super()._get_global_skills()
            | {Skill("mattpocock/skills#>=1.3.0")}
            | {Skill(PSTACK.format(name)) for name in PSTACK_SKILLS}
        )
