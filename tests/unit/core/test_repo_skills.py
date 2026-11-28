import hashlib
from pathlib import Path

import yaml

from src.python.core import repo_skills
from src.python.core.skills import GitSkill, Level, Skill

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0", Level.SHOWN)
OWN = Skill("owner/own/src/skills/drafting#main", Level.USER_ONLY)


def test_the_manifest_keeps_the_repos_own_fields_and_replaces_its_skills() -> None:
    existing = {
        "name": "kept-name",
        "version": "2.0.0",
        "scripts": {"x": "y"},
        "dependencies": {"apm": ["old/skills/gone#main"], "mcp": ["server"]},
    }
    assert repo_skills.repo_manifest(existing, {GRILLING}, "dir-name") == {
        "name": "kept-name",
        "version": "2.0.0",
        "scripts": {"x": "y"},
        "targets": ["agent-skills"],
        "dependencies": {"apm": [GRILLING.source], "mcp": ["server"]},
    }


def test_a_new_manifest_takes_the_repo_folder_name() -> None:
    assert repo_skills.repo_manifest({}, set(), "my-repo")["name"] == "my-repo"


def test_trial_and_private_sources_in_a_public_repo_are_refused() -> None:
    trial = Skill("owner/own/src/skills/trying#main", Level.SHOWN, trial=True)
    found = repo_skills.refusals(
        [GRILLING, OWN, trial], private_repo=False, private_sources={"owner/own"}
    )
    assert found == [
        "a skill from a private source is a Repo skill only in a private repo: drafting, trying",
        "trial is only for Global skills: trying",
    ]


def test_a_private_repo_may_hold_a_skill_from_a_private_source() -> None:
    assert (
        repo_skills.refusals(
            [GRILLING, OWN], private_repo=True, private_sources={"owner/own"}
        )
        == []
    )


def test_a_private_gitlab_source_is_matched_by_host_and_path() -> None:
    hosted = Skill(
        GitSkill(git="https://gitlab.example/team/sub/repo.git", path="s/x", ref="v1"),
        Level.SHOWN,
    )
    assert repo_skills.refusals(
        [hosted], private_repo=False, private_sources={"gitlab.example/team/sub/repo"}
    ) == ["a skill from a private source is a Repo skill only in a private repo: x"]


def test_global_copies_lists_each_user_level_entry_for_a_repo_skill(
    tmp_path: Path,
) -> None:
    (tmp_path / ".agents/skills/grilling").mkdir(parents=True)
    (tmp_path / ".claude/skills").mkdir(parents=True)
    (tmp_path / ".claude/skills/grilling").symlink_to(tmp_path / "gone")
    (tmp_path / ".agents/skills/other").mkdir()
    assert repo_skills.global_copies(tmp_path, ["grilling", "tdd"]) == [
        "~/.agents/skills/grilling",
        "~/.claude/skills/grilling",
    ]


def test_claude_skills_links_once_and_leaves_a_real_folder(tmp_path: Path) -> None:
    assert repo_skills.link_claude_skills(tmp_path)
    assert repo_skills.link_claude_skills(tmp_path)
    assert (tmp_path / ".claude/skills").readlink() == Path("../.agents/skills")
    other = tmp_path / "other"
    (other / ".claude/skills").mkdir(parents=True)
    assert not repo_skills.link_claude_skills(other)


def test_claude_settings_keep_other_keys_and_render_the_levels() -> None:
    settings, downgraded = repo_skills.claude_settings(
        {"model": "opus", "skillOverrides": {"gone": "off"}}, [GRILLING, OWN]
    )
    assert settings == {
        "model": "opus",
        "skillOverrides": {"drafting": "user-invocable-only", "grilling": "on"},
    }
    assert downgraded == []


def test_no_repo_skills_leave_no_skill_overrides() -> None:
    settings, _ = repo_skills.claude_settings({"skillOverrides": {"x": "on"}}, [])
    assert settings == {}


def _lock(root: Path, files: dict[str, str]) -> None:
    hashes = {
        name: "sha256:" + hashlib.sha256(text.encode()).hexdigest()
        for name, text in files.items()
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / "apm.lock.yaml").write_text(
        yaml.safe_dump({"dependencies": [{"deployed_file_hashes": hashes}]})
    )


def test_drifted_dirs_are_the_edited_or_extended_skill_folders(tmp_path: Path) -> None:
    _lock(
        tmp_path,
        {
            ".agents/skills/a/SKILL.md": "a\n",
            ".agents/skills/b/SKILL.md": "b\n",
            ".agents/skills/c/SKILL.md": "c\n",
        },
    )
    (tmp_path / ".agents/skills/a/SKILL.md").write_text("edited\n")
    (tmp_path / ".agents/skills/b/extra.md").write_text("extra\n")
    (tmp_path / ".agents/skills/c/SKILL.md").unlink()
    assert repo_skills.drifted_skill_dirs(tmp_path) == {
        Path(".agents/skills/a"),
        Path(".agents/skills/b"),
    }


def test_no_lock_means_no_drifted_dirs(tmp_path: Path) -> None:
    assert repo_skills.drifted_skill_dirs(tmp_path) == set()
