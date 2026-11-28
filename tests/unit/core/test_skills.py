import pytest

from src.python.core.skills import GitSkill, Level, Skill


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
