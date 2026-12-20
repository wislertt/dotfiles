from pathlib import Path
from typing import Any

import pytest
import yaml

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


# drift compares the manifest as parsed YAML, because oxfmt formats the committed files
DECLARED = {Skill("backnotprop/pstack/skills/architect#main")}

FORMATTED = """\
name: "global-skills"
version: "0.0.0"
targets:
    - "agent-skills"
dependencies:
    apm:
        - "backnotprop/pstack/skills/architect#main"
"""

LOCKED_ARCHITECT = {
    "repo_url": "backnotprop/pstack",
    "host": "github.com",
    "resolved_ref": "main",
    "virtual_path": "skills/architect",
}


def test_drift_passes_on_the_generated_manifest_and_its_lock(tmp_path: Path) -> None:
    (tmp_path / skills.MANIFEST_FILE).write_text(skills.manifest_text(DECLARED))
    (tmp_path / skills.LOCK_FILE).write_text(yaml.safe_dump(_lock(LOCKED_ARCHITECT)))
    assert skills.drift(tmp_path, DECLARED) is None


def test_drift_passes_when_the_manifest_is_formatted_differently(
    tmp_path: Path,
) -> None:
    (tmp_path / skills.MANIFEST_FILE).write_text(FORMATTED)
    (tmp_path / skills.LOCK_FILE).write_text(yaml.safe_dump(_lock(LOCKED_ARCHITECT)))
    assert skills.drift(tmp_path, DECLARED) is None


def test_drift_reports_a_manifest_with_different_declarations(tmp_path: Path) -> None:
    (tmp_path / skills.MANIFEST_FILE).write_text(
        FORMATTED.replace("architect", "arena")
    )
    (tmp_path / skills.LOCK_FILE).write_text(yaml.safe_dump(_lock(LOCKED_ARCHITECT)))
    assert skills.drift(tmp_path, DECLARED) == (
        f"{tmp_path / skills.MANIFEST_FILE} differs from the declared Global skills"
    )


SKILLS_AND_MCP = """[skills]
grilling user
tdd coo-main # not user

[cluster-overrides]
user grilling
tdd user

[mcp]
playwright user -- npx @playwright/mcp
"""


@pytest.mark.parametrize(
    ("text", "group"),
    [
        (SKILLS_AND_MCP, {"grilling"}),
        ("[skills]\ntdd coo-main\n", set()),
        ("", None),
        ("grilling user\n", None),
        ("[mcp]\nplaywright user -- npx @playwright/mcp\n", None),
    ],
    ids=[
        "user-only-in-skills",
        "skills-with-no-user",
        "empty",
        "no-section",
        "no-skills-section",
    ],
)
def test_user_group_reads_only_the_skills_section(
    tmp_path: Path, text: str, group: set[str] | None
) -> None:
    manifest = tmp_path / "placement-manifest"
    manifest.write_text(text)
    assert skills.user_group(manifest) == group


def test_user_group_is_none_for_a_missing_file_a_folder_or_undecodable_bytes(
    tmp_path: Path,
) -> None:
    undecodable = tmp_path / "undecodable"
    undecodable.write_bytes(b"[skills]\n\xff\xfe user\n")
    folder = tmp_path / "folder"
    folder.mkdir()
    for manifest in (tmp_path / "missing", folder, undecodable):
        assert skills.user_group(manifest) is None


def _link(link: Path, target: Path) -> Path:
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target, target_is_directory=True)
    return link


def test_unplaced_links_are_only_the_links_apply_makes(tmp_path: Path) -> None:
    home, lib_home = tmp_path / "home", tmp_path / "home/.local/share/lib"
    checkout = tmp_path / "checkout/drafting"
    for name in ("grilling", "tdd", "drafting"):
        (lib_home / skills.AGENT_SKILLS / name).mkdir(parents=True)
    checkout.mkdir(parents=True)
    agents = home / skills.AGENT_SKILLS
    made = _link(
        agents / "grilling", Path("../../.local/share/lib/.agents/skills/grilling")
    )
    claude = _link(
        home / skills.CLAUDE_SKILLS / "grilling", Path("../../.agents/skills/grilling")
    )
    _link(agents / "tdd", lib_home / skills.AGENT_SKILLS / "tdd")
    legacy = _link(agents / "drafting", checkout)
    found = skills.unplaced_links(
        home, lib_home, {"grilling", "tdd", "drafting"}, {"drafting": checkout}
    )
    assert sorted(found) == sorted([made, claude, legacy])
