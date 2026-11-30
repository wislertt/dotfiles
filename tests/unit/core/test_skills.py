from typing import Any

import pytest

from src.python.core import skills
from src.python.core.skills import GitSkill, Skill, ToolSkill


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
    assert Skill(source).name == name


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
        Skill(source)


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("mattpocock/skills#^1.3.0", True),
        ("mattpocock/skills/skills/productivity/grilling#^1.3.0", False),
        (
            GitSkill(git="https://git.example/o/r.git", path="skills/tidy", ref="v2"),
            False,
        ),
    ],
)
def test_a_repo_without_a_path_is_a_package(
    source: str | GitSkill, package: bool
) -> None:
    assert Skill(source).is_package is package


def test_a_tool_skill_is_declared_by_name_and_owner_without_a_source() -> None:
    orca = ToolSkill("orca-cli", owner="Orca")
    assert (orca.name, orca.owner) == ("orca-cli", "Orca")


@pytest.mark.parametrize(("name", "owner"), [("orca-cli", ""), ("", "Orca")])
def test_a_tool_skill_without_a_name_or_owner_is_rejected(
    name: str, owner: str
) -> None:
    with pytest.raises(ValueError, match="needs a name and an owner"):
        ToolSkill(name, owner=owner)


# lock dependencies as apm 0.39.1 wrote them in a sandbox HOME (trimmed to the identifying fields)
LOCKED_RANGE = {
    "repo_url": "mattpocock/skills",
    "host": "github.com",
    "resolved_ref": "v1.3.2",
    "virtual_path": "skills/productivity/grilling",
    "constraint": "^1.3.0",
}
LOCKED_BRANCH = {
    "repo_url": "mattpocock/skills",
    "host": "github.com",
    "resolved_ref": "main",
    "virtual_path": "skills/engineering/tdd",
}


def _manifest(*entries: str | dict[str, str]) -> dict[str, Any]:
    return {"dependencies": {"apm": list(entries)}}


def _lock(*deps: dict[str, Any]) -> dict[str, Any]:
    return {"lockfile_version": "4", "dependencies": list(deps)}


@pytest.mark.parametrize(
    ("manifest", "lock"),
    [
        (
            _manifest(
                "mattpocock/skills/skills/engineering/tdd#main",
                "mattpocock/skills/skills/productivity/grilling#^1.3.0",
            ),
            _lock(LOCKED_BRANCH, LOCKED_RANGE),
        ),
        (
            _manifest(
                {
                    "git": "https://github.com/mattpocock/skills.git",
                    "path": "skills/engineering/tdd",
                    "ref": "main",
                }
            ),
            _lock(LOCKED_BRANCH),
        ),
        (
            _manifest("mattpocock/skills/skills/productivity/grilling#v1.3.1"),
            _lock({**LOCKED_RANGE, "resolved_ref": "v1.3.1", "constraint": None}),
        ),
        (_manifest(), _lock()),
        (
            _manifest("mattpocock/skills#^1.3.0"),
            _lock({**LOCKED_RANGE, "virtual_path": None}),
        ),
    ],
)
def test_a_lock_matches_the_manifest_it_was_made_from(
    manifest: dict[str, Any], lock: dict[str, Any]
) -> None:
    assert skills.lock_matches(manifest, lock)


@pytest.mark.parametrize(
    ("manifest", "lock"),
    [
        (
            _manifest(
                "mattpocock/skills/skills/engineering/tdd#main",
                "mattpocock/skills/skills/productivity/grilling#^1.3.0",
            ),
            _lock(LOCKED_RANGE),
        ),
        (
            _manifest("mattpocock/skills/skills/productivity/grilling#^1.3.0"),
            _lock(LOCKED_RANGE, LOCKED_BRANCH),
        ),
        (
            _manifest("mattpocock/skills/skills/productivity/grilling#^1.4.0"),
            _lock(LOCKED_RANGE),
        ),
        (
            _manifest(
                {
                    "git": "https://gitlab.example/mattpocock/skills.git",
                    "path": "skills/engineering/tdd",
                    "ref": "main",
                }
            ),
            _lock(LOCKED_BRANCH),
        ),
    ],
    ids=["added", "dropped", "pin-moved", "other-host"],
)
def test_a_lock_no_longer_matches_a_changed_manifest(
    manifest: dict[str, Any], lock: dict[str, Any]
) -> None:
    assert not skills.lock_matches(manifest, lock)
