import json
import tomllib
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from src.python import bakefile
from src.python.commands import machine
from src.python.core import repo, signing
from src.python.core.skills import GitSkill, Level, Skill
from tests.unit.conftest import FakeCtx

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0", Level.SHOWN)
ON_GITLAB = Skill(
    GitSkill(
        git="https://gitlab.example/team/skills.git", path="skills/tidy", ref="^2.0.0"
    ),
    Level.USER_ONLY,
)


@pytest.fixture
def home(
    fake_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    del fake_repo
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv(machine.NAME_VAR, "test-mac")
    with (
        patch.object(bakefile.MyBakebook, "_assert_dotfiles_readiness"),
        patch.object(signing.SigningKey, "for_this_machine"),
        patch.object(
            bakefile.MyBakebook,
            "_get_global_skills",
            return_value={GRILLING, ON_GITLAB},
        ),
    ):
        yield home


def _apm_home(home: Path) -> Path:
    return home / ".local" / "state" / "dotfiles" / "apm"


def _apm_runs(fake_ctx: FakeCtx) -> list[tuple[list[str], dict[str, str]]]:
    return [
        (cmd, env)
        for cmd, env in zip(fake_ctx.commands, fake_ctx.envs, strict=True)
        if cmd[0] == "apm"
    ]


def test_setup_installs_global_skills_with_apm_home_before_apply(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    bakebook._setup_dotfiles()
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g"], {"APM_HOME": str(_apm_home(home))})
    ]
    firsts = [c[0] for c in fake_ctx.commands]
    assert firsts.index("apm") < firsts.index("mise")


def test_setup_writes_the_manifest_from_the_declarations(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    bakebook._setup_dotfiles()
    manifest = yaml.safe_load((_apm_home(home) / "apm.yml").read_text())
    assert manifest["targets"] == ["agent-skills"]
    assert manifest["dependencies"]["apm"] == [
        {
            "git": "https://gitlab.example/team/skills.git",
            "path": "skills/tidy",
            "ref": "^2.0.0",
        },
        "mattpocock/skills/skills/productivity/grilling#^1.3.0",
    ]


def test_apply_links_each_declared_skill_relatively_without_apm(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    bakebook._apply()
    claude = home / ".claude" / "skills"
    assert not claude.is_symlink()
    assert sorted(p.name for p in claude.iterdir()) == ["grilling", "tidy"]
    for name in ("grilling", "tidy"):
        assert (claude / name).readlink() == Path("../../.agents/skills") / name
    assert _apm_runs(fake_ctx) == []


def test_apply_resolves_a_link_once_the_skill_is_installed(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    installed = home / ".agents" / "skills" / "grilling"
    installed.mkdir(parents=True)
    (installed / "SKILL.md").write_text("---\nname: grilling\n---\n")
    bakebook._apply()
    assert (home / ".claude/skills/grilling/SKILL.md").read_text().startswith("---")


def test_apply_is_repeatable_and_leaves_what_it_does_not_own(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    drafted = home / ".claude" / "skills" / "tidy"
    drafted.mkdir(parents=True)
    bakebook._apply()
    bakebook._apply()
    assert drafted.is_dir() and not drafted.is_symlink()
    assert (home / ".claude/skills/grilling").is_symlink()


def test_bake_never_runs_apm_runtime_setup(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    del home
    bakebook._setup_dotfiles()
    assert not [c for c, _ in _apm_runs(fake_ctx) if "runtime" in c]


def test_the_public_bakebook_declares_an_upstream_skill_with_a_pin_and_level(
    bakebook: bakefile.MyBakebook,
) -> None:
    declared = {s.name: s for s in bakebook._get_global_skills()}
    assert (
        declared["grilling"].source
        == "mattpocock/skills/skills/productivity/grilling#^1.3.0"
    )
    assert declared["grilling"].level is Level.SHOWN


def test_apm_is_a_mise_tool_at_latest(bakebook: bakefile.MyBakebook) -> None:
    mise = tomllib.loads((repo.ROOT / "mise.toml").read_text())
    assert mise["tools"]["apm"] == "latest"
    assert "apm" in bakebook._get_required_cli_tools()


def _rendered(home: Path) -> dict[str, object]:
    return json.loads((home / ".local/state/dotfiles/claude/settings.json").read_text())


def test_apply_renders_every_declared_level_into_skill_overrides(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    bakebook._apply()
    assert _rendered(home) == {
        "skillOverrides": {"grilling": "on", "tidy": "user-invocable-only"}
    }


def test_apply_renders_the_levels_under_the_xdg_state_home(
    bakebook: bakefile.MyBakebook,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del home
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    bakebook._apply()
    rendered = tmp_path / "state/dotfiles/claude/settings.json"
    assert json.loads(rendered.read_text())["skillOverrides"]["grilling"] == "on"


def test_apply_renders_before_mise_merges_the_settings(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    seen: list[bool] = []
    run = fake_ctx.run

    def record(cmd: list[str], **kwargs: object) -> object:
        if cmd[:1] == ["mise"]:
            seen.append((home / ".local/state/dotfiles/claude/settings.json").is_file())
        return run(cmd, **kwargs)

    with patch.object(fake_ctx, "run", side_effect=record):
        bakebook._apply()
    assert seen == [True]


def test_apply_leaves_every_skill_file_alone(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    installed = home / ".agents" / "skills" / "grilling"
    installed.mkdir(parents=True)
    skill_md = "---\nname: grilling\ndescription: Grill the user\n---\n"
    (installed / "SKILL.md").write_text(skill_md)
    bakebook._apply()
    assert [p.name for p in installed.iterdir()] == ["SKILL.md"]
    assert (installed / "SKILL.md").read_text() == skill_md


def test_mise_merges_the_rendered_levels_as_enforced_keys() -> None:
    entries = tomllib.loads((repo.ROOT / "mise.toml").read_text())["dotfiles"]
    assert entries["~/.claude/settings.json/skills"] == {
        "source": "src/merge/.claude/settings.skills.json.tera",
        "template": "tera",
        "merge": True,
    }


DOCUMENTS = Skill(
    "anthropics/skills/document-skills#^1.0.0", Level.SHOWN, off_inside=("pdf", "docx")
)


def test_lint_fails_on_a_skill_declared_off_on_its_own(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    off = Skill("mattpocock/skills/skills/misc/unused#^1.0.0", Level.OFF)
    with (
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, off}
        ),
        pytest.raises(SystemExit, match="unused"),
    ):
        bakebook._lint_skill_levels()


def test_lint_accepts_off_for_a_skill_inside_a_package_that_cannot_be_split(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, DOCUMENTS}
    ):
        bakebook._lint_skill_levels()


def test_apply_renders_off_for_each_skill_inside_a_package(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={DOCUMENTS}
    ):
        bakebook._apply()
    assert _rendered(home) == {
        "skillOverrides": {"document-skills": "on", "docx": "off", "pdf": "off"}
    }


def test_public_settings_turn_off_synced_and_bundled_skills() -> None:
    entries = tomllib.loads((repo.ROOT / "mise.toml").read_text())["dotfiles"]
    entry = entries["~/.claude/settings.json/public"]
    assert entry["merge"] is True
    settings = json.loads((repo.ROOT / entry["source"]).read_text())
    assert settings["syncClaudeAiSkills"] is False
    assert settings["disableBundledSkills"] is True
