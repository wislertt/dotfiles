import pytest

from src.python.core.skills import (
    CLAUDE,
    GitSkill,
    Harness,
    Level,
    Rendering,
    Skill,
    render_levels,
)


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("mattpocock/skills/skills/productivity/grilling#^1.3.0", "grilling"),
        ("wislertt/dotfiles-private/src/skills/commit#main", "commit"),
        (
            GitSkill(
                git="https://git.example/o/r.git", path="skills/tidy", ref="v2.0.0"
            ),
            "tidy",
        ),
    ],
)
def test_a_skill_is_named_after_its_folder(source: str | GitSkill, name: str) -> None:
    assert Skill(source, Level.SHOWN).name == name


@pytest.mark.parametrize(
    "source",
    [
        "mattpocock/skills/skills/productivity/grilling",
        "grilling#^1.3.0",
        GitSkill(git="https://git.example/o/r.git", path="skills/tidy", ref=""),
    ],
)
def test_a_skill_without_a_pin_or_owner_is_rejected(source: str | GitSkill) -> None:
    with pytest.raises(ValueError, match="needs"):
        Skill(source, Level.SHOWN)


def test_claude_code_expresses_every_level() -> None:
    declared = [
        Skill("o/r/shown#^1.0.0", Level.SHOWN),
        Skill("o/r/typed#^1.0.0", Level.USER_ONLY),
        Skill("o/r/off#^1.0.0", Level.OFF),
    ]
    assert render_levels(CLAUDE, declared) == Rendering(
        {"off": "off", "shown": "on", "typed": "user-invocable-only"}, []
    )


def test_a_level_the_harness_cannot_express_falls_back_to_shown_and_is_reported() -> (
    None
):
    off_only = Harness("Off-only", {Level.SHOWN: "enabled", Level.OFF: "disabled"})
    declared = [
        Skill("o/r/typed#^1.0.0", Level.USER_ONLY),
        Skill("o/r/off#^1.0.0", Level.OFF),
    ]
    assert render_levels(off_only, declared) == Rendering(
        {"off": "disabled", "typed": "enabled"}, ["typed"]
    )
