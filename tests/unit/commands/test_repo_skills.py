import hashlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import PropertyMock, patch

import pytest
import typer
import yaml
from bakelib import BaseSpace

from src.python.commands.repo_skills import RepoSkillsMixin
from src.python.core.skills import GitSkill, Level, Skill
from tests.unit.conftest import FakeCtx

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0", Level.SHOWN)
ON_GITLAB = Skill(
    GitSkill(
        git="https://gitlab.example/team/skills.git", path="skills/tidy", ref="^2.0.0"
    ),
    Level.USER_ONLY,
)


class RepoBook(RepoSkillsMixin, BaseSpace):
    """A minimal bakebook for any repo: only the Repo skills mixin on top of bakelib."""

    def _get_repo_skills(self) -> set[Skill]:
        return super()._get_repo_skills() | set(DECLARED)

    def _private_skill_sources(self) -> set[str]:
        return {*super()._private_skill_sources(), "owner/own"}


DECLARED = {GRILLING, ON_GITLAB}


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "my-repo"
    root.mkdir()
    monkeypatch.chdir(root)
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return root


@pytest.fixture
def book(fake_ctx: FakeCtx, root: Path) -> Iterator[RepoBook]:
    del root
    with patch.object(RepoBook, "ctx", new_callable=PropertyMock) as ctx:
        ctx.return_value = fake_ctx
        book = RepoBook()
        fake_ctx.commands.clear()
        fake_ctx.envs.clear()
        fake_ctx.cwds.clear()
        yield book


def _apm(fake_ctx: FakeCtx) -> list[list[str]]:
    return [c for c in fake_ctx.commands if c[0] == "apm"]


def _manifest(root: Path) -> dict:
    return yaml.safe_load((root / "apm.yml").read_text())


def test_sync_writes_the_declarations_into_a_new_manifest_then_installs(
    book: RepoBook, fake_ctx: FakeCtx, root: Path
) -> None:
    book.repo_skills_sync()
    assert _manifest(root) == {
        "name": "my-repo",
        "version": "0.0.0",
        "targets": ["agent-skills"],
        "dependencies": {
            "apm": [
                {
                    "git": "https://gitlab.example/team/skills.git",
                    "path": "skills/tidy",
                    "ref": "^2.0.0",
                },
                "mattpocock/skills/skills/productivity/grilling#^1.3.0",
            ]
        },
    }
    assert _apm(fake_ctx) == [
        ["apm", "install"],
        ["apm", "audit", "--ci", "--policy", "apm-policy.yml"],
    ]


def test_sync_writes_a_policy_that_blocks_unmanaged_skill_folders(
    book: RepoBook, root: Path
) -> None:
    book.repo_skills_sync()
    policy = yaml.safe_load((root / "apm-policy.yml").read_text())
    assert policy["enforcement"] == "block"
    assert policy["unmanaged_files"] == {
        "action": "deny",
        "directories": [".agents/skills"],
    }


def test_sync_links_claude_skills_to_the_one_committed_copy(
    book: RepoBook, root: Path
) -> None:
    book.repo_skills_sync()
    link = root / ".claude" / "skills"
    assert link.is_symlink()
    assert link.readlink() == Path("../.agents/skills")


def test_sync_leaves_a_real_claude_skills_folder_alone_and_check_fails(
    book: RepoBook, root: Path
) -> None:
    (root / ".claude" / "skills" / "mine").mkdir(parents=True)
    with pytest.raises(typer.Exit):
        book.repo_skills_sync()
    assert not (root / ".claude" / "skills").is_symlink()
    assert (root / ".claude" / "skills" / "mine").is_dir()


def test_sync_renders_each_level_into_the_committed_claude_settings(
    book: RepoBook, root: Path
) -> None:
    settings = root / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"permissions": {"allow": ["Bash(ls)"]}}')
    book.repo_skills_sync()
    assert json.loads(settings.read_text()) == {
        "permissions": {"allow": ["Bash(ls)"]},
        "skillOverrides": {"grilling": "on", "tidy": "user-invocable-only"},
    }


AUDIT = ["apm", "audit", "--ci", "--policy", "apm-policy.yml"]


def test_sync_only_audits_when_the_manifest_and_skills_already_match(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    book.repo_skills_sync()
    fake_ctx.commands.clear()
    book.repo_skills_sync()
    assert _apm(fake_ctx) == [AUDIT]


def _install_locked(root: Path, files: dict[str, str]) -> None:
    """Skill files on disk and a lock holding their hashes, as a frozen install leaves them."""
    hashes = {}
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        hashes[name] = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
    deps = [
        {"repo_url": "o/r", "deployed_file_hashes": {name: h}}
        for name, h in hashes.items()
    ]
    (root / "apm.lock.yaml").write_text(yaml.safe_dump({"dependencies": deps}))


def _heal_on_install(monkeypatch: pytest.MonkeyPatch, fake_ctx: FakeCtx) -> None:
    """The audit fails until apm installs, as it does on a drifted checkout."""
    fake_ctx.failing.add(" ".join(AUDIT))
    run = fake_ctx.run

    def healing_run(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "install"]:
            fake_ctx.failing.clear()
        return run(cmd, **kwargs)

    monkeypatch.setattr(fake_ctx, "run", healing_run)


def test_sync_discards_an_edited_skill_then_installs_frozen(
    book: RepoBook, fake_ctx: FakeCtx, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.repo_skills_sync()
    _install_locked(
        root,
        {
            ".agents/skills/grilling/SKILL.md": "# grilling",
            ".agents/skills/tidy/SKILL.md": "# tidy",
        },
    )
    (root / ".agents/skills/grilling/SKILL.md").write_text("# grilling, edited")
    (root / ".agents/skills/tidy/notes.md").write_text("extra")
    fake_ctx.commands.clear()
    _heal_on_install(monkeypatch, fake_ctx)
    book.repo_skills_sync()
    assert not (root / ".agents/skills/grilling").exists()
    assert not (root / ".agents/skills/tidy").exists()
    assert _apm(fake_ctx) == [AUDIT, ["apm", "install", "--frozen"], AUDIT]


def test_sync_keeps_a_skill_that_matches_the_lock_and_leaves_strays_for_check(
    book: RepoBook, fake_ctx: FakeCtx, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.repo_skills_sync()
    _install_locked(root, {".agents/skills/grilling/SKILL.md": "# grilling"})
    (root / ".agents/skills/stray").mkdir()
    (root / ".agents/skills/stray/SKILL.md").write_text("# stray")
    fake_ctx.failing.add(" ".join(AUDIT))
    with pytest.raises(typer.Exit):
        book.repo_skills_sync()
    assert (root / ".agents/skills/grilling/SKILL.md").read_text() == "# grilling"
    assert (root / ".agents/skills/stray").is_dir()


def test_sync_drops_a_skill_removed_from_the_bakebook(
    book: RepoBook, fake_ctx: FakeCtx, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.repo_skills_sync()
    fake_ctx.commands.clear()
    monkeypatch.setattr(sys.modules[__name__], "DECLARED", {ON_GITLAB})
    book.repo_skills_sync()
    assert "grilling" not in (root / "apm.yml").read_text()
    assert _apm(fake_ctx) == [["apm", "install"], AUDIT]


def test_check_fails_on_a_hand_edited_manifest_without_running_apm(
    book: RepoBook, fake_ctx: FakeCtx, root: Path
) -> None:
    book.repo_skills_sync()
    manifest = root / "apm.yml"
    manifest.write_text(manifest.read_text().replace("^2.0.0", "^2.1.0"))
    fake_ctx.commands.clear()
    with pytest.raises(typer.Exit):
        book.repo_skills_check()
    assert _apm(fake_ctx) == []


def test_check_fails_when_the_audit_finds_drift(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    book.repo_skills_sync()
    fake_ctx.commands.clear()
    fake_ctx.failing.add(" ".join(AUDIT))
    with pytest.raises(typer.Exit):
        book.repo_skills_check()
    assert _apm(fake_ctx) == [AUDIT]


def test_check_fails_when_a_level_changed_in_the_bakebook(
    book: RepoBook, fake_ctx: FakeCtx, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.repo_skills_sync()
    fake_ctx.commands.clear()
    monkeypatch.setattr(
        sys.modules[__name__],
        "DECLARED",
        {Skill(GRILLING.source, Level.USER_ONLY), ON_GITLAB},
    )
    with pytest.raises(typer.Exit):
        book.repo_skills_check()
    assert _apm(fake_ctx) == []


def test_check_fails_without_the_stray_policy(
    book: RepoBook, fake_ctx: FakeCtx, root: Path
) -> None:
    book.repo_skills_sync()
    (root / "apm-policy.yml").unlink()
    with pytest.raises(typer.Exit):
        book.repo_skills_check()


def test_check_passes_on_a_synced_repo_after_the_formatter_reindents_it(
    book: RepoBook, fake_ctx: FakeCtx, root: Path
) -> None:
    book.repo_skills_sync()
    policy = root / "apm-policy.yml"
    policy.write_text(policy.read_text().replace("- ", "    - "))
    settings = root / ".claude" / "settings.json"
    settings.write_text(json.dumps(json.loads(settings.read_text()), indent=2))
    fake_ctx.commands.clear()
    book.repo_skills_check()
    assert _apm(fake_ctx) == [AUDIT]


SKILL_PATHS = ["apm.yml", "apm.lock.yaml", ".agents/skills", ".claude/settings.json"]


def test_update_moves_the_pins_then_prints_the_files_to_review(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    book.repo_skills_update()
    assert fake_ctx.commands == [
        ["apm", "update", "--yes"],
        ["git", "status", "--short", "--", *SKILL_PATHS],
        ["git", "diff", "--stat", "--", *SKILL_PATHS],
    ]


def test_outdated_lists_newer_versions_and_never_fails(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    fake_ctx.failing.add("apm outdated")
    book.repo_skills_outdated()
    assert fake_ctx.commands == [["apm", "outdated"]]


@pytest.mark.parametrize(
    ("hook", "step"),
    [
        ("_setup_project", ["apm", "install"]),
        ("_update_project", ["apm", "update", "--yes"]),
    ],
)
def test_setup_syncs_and_update_updates_after_the_base_step(
    book: RepoBook, fake_ctx: FakeCtx, hook: str, step: list[str]
) -> None:
    with patch.object(
        BaseSpace, hook, side_effect=lambda: fake_ctx.commands.append(["base"])
    ):
        getattr(book, hook)()
    assert fake_ctx.commands[0] == ["base"]
    assert _apm(fake_ctx)[0] == step


def test_lint_runs_the_offline_check_on_a_synced_repo(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    book.repo_skills_sync()
    fake_ctx.commands.clear()
    with patch.object(BaseSpace, "_lint_fast"):
        book._lint_fast()
    assert _apm(fake_ctx) == [AUDIT]


def test_lint_fails_on_a_repo_that_was_never_synced(
    book: RepoBook, fake_ctx: FakeCtx
) -> None:
    with patch.object(BaseSpace, "_lint_fast"), pytest.raises(typer.Exit):
        book._lint_fast()
    assert _apm(fake_ctx) == []


def test_setup_installs_apm_and_registers_the_skills_group(book: RepoBook) -> None:
    assert "apm" in book._get_mise_tools()
    assert "apm" in book._get_required_cli_tools()
    assert "skills" in book.get_group_kwargs()
    assert "apm_modules/" in book._get_gitignore_lines()


def test_a_repo_without_repo_skills_is_left_alone(
    book: RepoBook, fake_ctx: FakeCtx, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.modules[__name__], "DECLARED", set())
    book.repo_skills_sync()
    book.repo_skills_check()
    book.repo_skills_update()
    book.repo_skills_outdated()
    assert fake_ctx.commands == []
    assert list(root.iterdir()) == []


def test_sync_under_dry_run_writes_nothing(
    book: RepoBook, fake_ctx: FakeCtx, root: Path
) -> None:
    fake_ctx.dry_run = True
    book.repo_skills_sync()
    assert list(root.iterdir()) == []
    assert ["apm", "install"] in _apm(fake_ctx)


@pytest.mark.parametrize("step", ["repo_skills_sync", "repo_skills_check"])
def test_a_trial_flag_on_a_repo_skill_fails_before_anything_is_written(
    book: RepoBook,
    fake_ctx: FakeCtx,
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    step: str,
) -> None:
    drafting = Skill("owner/own/src/skills/drafting#main", Level.SHOWN, trial=True)
    monkeypatch.setattr(sys.modules[__name__], "DECLARED", {GRILLING, drafting})
    with pytest.raises(typer.Exit):
        getattr(book, step)()
    err = capsys.readouterr().err
    assert "trial" in err and "drafting" in err
    assert fake_ctx.commands == []
    assert list(root.iterdir()) == []


OWN = Skill("owner/own/src/skills/drafting#main", Level.SHOWN)


@pytest.mark.parametrize("step", ["repo_skills_sync", "repo_skills_check"])
def test_a_skill_from_a_private_source_is_refused_in_a_public_repo(
    book: RepoBook,
    fake_ctx: FakeCtx,
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    step: str,
) -> None:
    monkeypatch.setattr(sys.modules[__name__], "DECLARED", {GRILLING, OWN})
    with pytest.raises(typer.Exit):
        getattr(book, step)()
    err = capsys.readouterr().err
    assert "private repo" in err and "drafting" in err
    assert fake_ctx.commands == []
    assert list(root.iterdir()) == []


def test_a_private_repo_syncs_a_skill_from_a_private_source(
    book: RepoBook, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.modules[__name__], "DECLARED", {GRILLING, OWN})
    with patch.object(RepoBook, "_repo_is_private", return_value=True):
        book.repo_skills_sync()
    assert (
        "owner/own/src/skills/drafting#main" in _manifest(root)["dependencies"]["apm"]
    )


@pytest.mark.parametrize("where", [".agents/skills", ".claude/skills"])
def test_check_fails_on_a_repo_skill_also_installed_globally(
    book: RepoBook, root: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    book.repo_skills_sync()
    (Path.home() / where / "grilling").mkdir(parents=True)
    capsys.readouterr()
    with pytest.raises(typer.Exit):
        book.repo_skills_check()
    err = capsys.readouterr().err
    assert f"~/{where}/grilling" in err
    assert "tidy" not in err
    del root


def test_sync_writes_its_files_then_fails_on_a_repo_skill_also_installed_globally(
    book: RepoBook, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (Path.home() / ".agents/skills/grilling").mkdir(parents=True)
    with pytest.raises(typer.Exit):
        book.repo_skills_sync()
    assert "~/.agents/skills/grilling" in capsys.readouterr().err
    assert (root / "apm.yml").is_file()
