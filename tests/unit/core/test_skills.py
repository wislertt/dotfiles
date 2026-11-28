from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from src.python.core import repo, skills
from src.python.core.skills import (
    CLAUDE,
    GitSkill,
    Harness,
    Level,
    Rendering,
    Skill,
    ToolSkill,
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


def test_a_tool_skill_is_declared_by_name_and_owner_without_a_source() -> None:
    orca = ToolSkill("orca-cli", owner="Orca", level=Level.SHOWN)
    assert (orca.name, orca.owner, orca.level) == ("orca-cli", "Orca", Level.SHOWN)


@pytest.mark.parametrize(("name", "owner"), [("orca-cli", ""), ("", "Orca")])
def test_a_tool_skill_without_a_name_or_owner_is_rejected(
    name: str, owner: str
) -> None:
    with pytest.raises(ValueError, match="needs a name and an owner"):
        ToolSkill(name, owner=owner, level=Level.SHOWN)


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


@pytest.mark.parametrize(
    ("source", "folder"),
    [
        ("owner/own/src/skills/commit#main", "src/skills/commit"),
        ("owner/own/src/skills/nested/commit#main", None),
        ("owner/other/src/skills/commit#main", None),
        ("mattpocock/skills/skills/engineering/tdd#main", None),
    ],
)
def test_an_own_skill_lives_in_the_companions_src_skills(
    source: str, folder: str | None
) -> None:
    found = skills.own_folder(Skill(source, Level.SHOWN), "owner/own")
    assert found == (PurePosixPath(folder) if folder else None)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/owner/own.git",
        "https://github.com/owner/own",
        "git@github.com:owner/own.git",
    ],
)
def test_the_private_companion_is_read_from_gitmodules(
    fake_repo: Path, url: str
) -> None:
    (fake_repo / ".gitmodules").write_text(
        '[submodule "other"]\n\tpath = other\n\turl = https://github.com/x/y.git\n'
        f'[submodule "private"]\n\tpath = private\n\turl = {url}\n'
    )
    assert repo.private_companion() == "owner/own"


def test_no_gitmodules_means_no_private_companion(fake_repo: Path) -> None:
    del fake_repo
    assert repo.private_companion() is None
