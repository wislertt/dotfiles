import json
import tomllib
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from src.python import bakefile
from src.python.commands import global_skills, machine, private_skills
from src.python.commands.public_skills import PublicSkillsMixin
from src.python.core import repo, signing, skills
from src.python.core.skills import GitSkill, Level, Skill, ToolSkill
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


TDD_LOCKED = {
    "repo_url": "mattpocock/skills",
    "host": "github.com",
    "resolved_ref": "main",
    "virtual_path": "skills/engineering/tdd",
}
GRILLING_LOCKED = {
    "repo_url": "mattpocock/skills",
    "host": "github.com",
    "resolved_ref": "v1.3.2",
    "virtual_path": "skills/productivity/grilling",
    "constraint": "^1.3.0",
}
TIDY_LOCKED = {
    "repo_url": "team/skills",
    "host": "gitlab.example",
    "resolved_ref": "v2.1.0",
    "virtual_path": "skills/tidy",
    "constraint": "^2.0.0",
}


@pytest.fixture
def private_apm(fake_repo: Path, home: Path) -> Path:
    """The private companion's APM_HOME, with the companion checked out."""
    del home
    (fake_repo / "private" / "src").mkdir(parents=True)
    return fake_repo / "private" / "src" / "lib" / "apm"


def _commit(apm_home: Path, entries: list[str | dict[str, str]], deps: list) -> None:
    apm_home.mkdir(parents=True, exist_ok=True)
    manifest = {
        "name": "global-skills",
        "version": "0.0.0",
        "targets": ["agent-skills"],
        "dependencies": {"apm": entries},
    }
    (apm_home / "apm.yml").write_text(yaml.safe_dump(manifest, sort_keys=False))
    (apm_home / "apm.lock.yaml").write_text(yaml.safe_dump({"dependencies": deps}))


CURRENT = [
    {
        "git": "https://gitlab.example/team/skills.git",
        "path": "skills/tidy",
        "ref": "^2.0.0",
    },
    "mattpocock/skills/skills/productivity/grilling#^1.3.0",
]


def test_with_private_setup_installs_exactly_what_the_lock_says(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    bakebook._setup_dotfiles()
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g", "--frozen"], {"APM_HOME": str(private_apm)})
    ]


def test_with_private_a_dropped_declaration_is_relocked_and_removed(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    tdd = "mattpocock/skills/skills/engineering/tdd#main"
    _commit(private_apm, [*CURRENT, tdd], [GRILLING_LOCKED, TIDY_LOCKED, TDD_LOCKED])
    bakebook._setup_dotfiles()
    # --frozen keeps a package the lock still holds; only a plain install drops it from the lock
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g"], {"APM_HOME": str(private_apm)})
    ]
    manifest = yaml.safe_load((private_apm / "apm.yml").read_text())
    assert manifest["dependencies"]["apm"] == CURRENT


def test_with_private_and_no_lock_yet_setup_writes_the_manifest_there_and_locks(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    bakebook._setup_dotfiles()
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g"], {"APM_HOME": str(private_apm)})
    ]
    assert (private_apm / "apm.yml").is_file()
    assert not _apm_home(home).exists()


def test_with_private_lint_passes_when_manifest_and_lock_are_current(
    bakebook: bakefile.MyBakebook, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    bakebook._lint_global_skills()


def test_with_private_lint_fails_when_the_committed_manifest_is_stale(
    bakebook: bakefile.MyBakebook, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT[1:], [GRILLING_LOCKED])
    with pytest.raises(SystemExit, match="apm.yml"):
        bakebook._lint_global_skills()


def test_with_private_lint_fails_when_the_lock_no_longer_matches_the_manifest(
    bakebook: bakefile.MyBakebook, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED])
    with pytest.raises(SystemExit, match="apm.lock.yaml"):
        bakebook._lint_global_skills()


def test_with_private_lint_fails_when_there_is_no_lock(
    bakebook: bakefile.MyBakebook, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [])
    (private_apm / "apm.lock.yaml").unlink()
    with pytest.raises(SystemExit, match="apm.lock.yaml"):
        bakebook._lint_global_skills()


def test_without_private_lint_checks_no_manifest(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    bakebook._lint_global_skills()


def test_lint_runs_the_global_skills_check(
    bakebook: bakefile.MyBakebook, private_apm: Path
) -> None:
    del private_apm
    with (
        patch("bakelib.space.PythonSpace._lint_fast"),
        patch.object(bakefile.MyBakebook, "_lint_shell"),
        patch.object(bakefile.MyBakebook, "_assert_global_fnox_empty"),
        patch.object(bakefile.MyBakebook, "_lint_brewfiles"),
        patch.object(bakefile.MyBakebook, "_lint_secret_writers"),
        pytest.raises(SystemExit, match="apm.yml"),
    ):
        bakebook._lint_fast()


def test_the_private_mixin_adds_its_declarations_to_the_public_ones(
    fake_repo: Path,
) -> None:
    module = fake_repo / "private" / "src" / "python" / "global_skills.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        "from src.python.commands.public_skills import PublicSkillsMixin\n"
        "from src.python.core.skills import Level, Skill\n\n\n"
        "class PrivateSkillsMixin(PublicSkillsMixin):\n"
        "    def _get_global_skills(self):\n"
        "        return super()._get_global_skills() | {\n"
        '            Skill("owner/own/src/skills/commit#main", Level.SHOWN)\n'
        "        }\n"
    )
    mixin = private_skills.private_or_public_skills_mixin(fake_repo)
    declared = {s.name for s in mixin._get_global_skills(object.__new__(mixin))}
    assert {"commit", "grilling"} <= declared


def test_without_private_the_public_declarations_stand_alone(fake_repo: Path) -> None:
    assert private_skills.private_or_public_skills_mixin(fake_repo) is PublicSkillsMixin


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


ORCA_CLI = ToolSkill("orca-cli", owner="Orca", level=Level.SHOWN)
ORCHESTRATION = ToolSkill("orchestration", owner="Orca", level=Level.USER_ONLY)


@pytest.fixture
def tool_skills(home: Path) -> Iterator[Path]:
    with patch.object(
        bakefile.MyBakebook,
        "_get_tool_skills",
        return_value={ORCA_CLI, ORCHESTRATION},
    ):
        yield home


def test_setup_leaves_tool_skills_out_of_the_manifest(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, tool_skills: Path
) -> None:
    bakebook._setup_dotfiles()
    manifest = (_apm_home(tool_skills) / "apm.yml").read_text()
    assert "orca" not in manifest and "orchestration" not in manifest
    assert [c for c, _ in _apm_runs(fake_ctx)] == [["apm", "install", "-g"]]


def test_apply_renders_tool_skill_levels_without_linking_them(
    bakebook: bakefile.MyBakebook, tool_skills: Path
) -> None:
    bakebook._apply()
    assert _rendered(tool_skills) == {
        "skillOverrides": {
            "grilling": "on",
            "orca-cli": "on",
            "orchestration": "user-invocable-only",
            "tidy": "user-invocable-only",
        }
    }
    claude = tool_skills / ".claude" / "skills"
    assert sorted(p.name for p in claude.iterdir()) == ["grilling", "tidy"]


def test_lint_accepts_off_for_a_tool_skill(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    off = ToolSkill("orca-computer-use", owner="Orca", level=Level.OFF)
    with patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={off}):
        bakebook._lint_skill_levels()


def test_lint_fails_on_a_tool_skill_also_declared_with_a_source(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    clash = ToolSkill("grilling", owner="Orca", level=Level.USER_ONLY)
    with (
        patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={clash}),
        pytest.raises(SystemExit, match="grilling"),
    ):
        bakebook._lint_skill_levels()


def _deployed(locked: dict[str, str], name: str) -> dict[str, object]:
    return {
        **locked,
        "deployed_files": [f".agents/skills/{name}", f".agents/skills/{name}/SKILL.md"],
    }


def _install(home: Path, name: str) -> None:
    folder = home / ".agents" / "skills" / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    link = home / ".claude" / "skills" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(Path("../../.agents/skills") / name, target_is_directory=True)


def _skill_entries(home: Path, where: str) -> list[str]:
    return sorted(p.name for p in (home / where).iterdir())


def test_with_private_setup_removes_a_skill_the_pulled_lock_no_longer_deploys(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    _commit(
        private_apm,
        [*CURRENT, "mattpocock/skills/skills/engineering/tdd#main"],
        [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TDD_LOCKED, "tdd")],
    )
    for name in ("grilling", "tdd"):
        _install(home, name)
    bakebook._setup_dotfiles()
    # another machine dropped tdd and committed; this one pulls the new lock
    _commit(
        private_apm,
        CURRENT,
        [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TIDY_LOCKED, "tidy")],
    )
    bakebook._setup_dotfiles()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
    assert "tdd" not in _skill_entries(home, ".claude/skills")
    assert (home / ".claude/skills/grilling").is_symlink()


def test_setup_never_deletes_a_skill_folder_no_install_deployed(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _install(home, "draft")
    bakebook._setup_dotfiles()
    _commit(private_apm, CURRENT, [_deployed(TIDY_LOCKED, "tidy")])
    bakebook._setup_dotfiles()
    assert "draft" in _skill_entries(home, ".agents/skills")
    assert (home / ".claude/skills/draft").is_symlink()


def test_without_private_setup_removes_a_skill_the_install_no_longer_deploys(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    lock = _apm_home(home) / "apm.lock.yaml"
    deployed = [[_deployed(GRILLING_LOCKED, "grilling"), _deployed(TDD_LOCKED, "tdd")]]
    run = fake_ctx.run

    def install(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "install"]:
            lock.write_text(yaml.safe_dump({"dependencies": deployed[0]}))
        return run(cmd, **kwargs)

    for name in ("grilling", "tdd"):
        _install(home, name)
    with patch.object(fake_ctx, "run", side_effect=install):
        bakebook._setup_dotfiles()
        deployed[0] = [_deployed(GRILLING_LOCKED, "grilling")]
        bakebook._setup_dotfiles()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
    assert "tdd" not in _skill_entries(home, ".claude/skills")


def test_setup_leaves_a_dropped_skill_name_that_claude_holds_as_something_else(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(TDD_LOCKED, "tdd")])
    bakebook._setup_dotfiles()
    (home / ".claude/skills/tdd").mkdir(parents=True)
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    bakebook._setup_dotfiles()
    assert (home / ".claude/skills/tdd").is_dir()


def test_apply_never_removes_a_skill_the_lock_dropped(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(TDD_LOCKED, "tdd")])
    _install(home, "tdd")
    bakebook._setup_dotfiles()
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    bakebook._apply()
    assert _skill_entries(home, ".agents/skills") == ["tdd"]


DRAFTING = Skill("owner/own/src/skills/drafting#main", Level.USER_ONLY, trial=True)


@pytest.fixture
def on_trial(private_apm: Path, fake_repo: Path) -> Path:
    """An Own skill on trial, with its folder in the private checkout; returns that folder."""
    del private_apm
    (fake_repo / ".gitmodules").write_text(
        '[submodule "private"]\n'
        "\tpath = private\n"
        "\turl = https://github.com/owner/own.git\n"
        "\tbranch = main\n"
    )
    folder = fake_repo / "private" / "src" / "skills" / "drafting"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: drafting\n---\n")
    return folder


@pytest.fixture
def declared(on_trial: Path) -> Iterator[None]:
    del on_trial
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, DRAFTING}
    ):
        yield


def test_a_trial_skill_is_left_out_of_the_manifest(
    bakebook: bakefile.MyBakebook, private_apm: Path, declared: None
) -> None:
    bakebook._setup_dotfiles()
    manifest = yaml.safe_load((private_apm / "apm.yml").read_text())
    assert manifest["dependencies"]["apm"] == [
        "mattpocock/skills/skills/productivity/grilling#^1.3.0"
    ]


def test_apply_links_a_trial_skill_to_the_private_checkout_so_an_edit_is_live(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    on_trial: Path,
    declared: None,
) -> None:
    bakebook._apply()
    assert (home / ".agents/skills/drafting").readlink() == on_trial
    (on_trial / "SKILL.md").write_text(
        "---\nname: drafting\ndescription: edited\n---\n"
    )
    assert "edited" in (home / ".claude/skills/drafting/SKILL.md").read_text()
    assert _rendered(home)["skillOverrides"] == {
        "drafting": "user-invocable-only",
        "grilling": "on",
    }
    assert _apm_runs(fake_ctx) == []


def test_apply_leaves_an_installed_copy_in_place_of_a_trial_link(
    bakebook: bakefile.MyBakebook, home: Path, declared: None
) -> None:
    installed = home / ".agents/skills/drafting"
    installed.mkdir(parents=True)
    bakebook._apply()
    assert installed.is_dir() and not installed.is_symlink()


@pytest.mark.parametrize(
    "skill",
    [
        Skill("mattpocock/skills/skills/engineering/tdd#main", Level.SHOWN, trial=True),
        Skill("someone/own/src/skills/drafting#main", Level.SHOWN, trial=True),
        Skill("owner/own/docs/drafting#main", Level.SHOWN, trial=True),
    ],
    ids=["upstream", "another-owner", "outside-src-skills"],
)
def test_a_trial_flag_is_refused_on_anything_but_an_own_skill(
    bakebook: bakefile.MyBakebook, home: Path, on_trial: Path, skill: Skill
) -> None:
    del on_trial
    with (
        patch.object(bakefile.MyBakebook, "_get_global_skills", return_value={skill}),
        pytest.raises(SystemExit, match=f"trial is only for Own skills.*{skill.name}"),
    ):
        bakebook._apply()
    assert not (home / ".agents/skills" / skill.name).exists()


def test_lint_warns_for_each_skill_on_trial(
    bakebook: bakefile.MyBakebook, declared: None
) -> None:
    with patch.object(global_skills, "console") as console:
        bakebook._lint_trial_skills()
    warned = [c.args[0] for c in console.warning.call_args_list]
    assert len(warned) == 1 and "drafting" in warned[0]
    assert "grilling" not in warned[0]


def test_lint_runs_the_trial_check(
    bakebook: bakefile.MyBakebook, home: Path, on_trial: Path
) -> None:
    del home, on_trial
    upstream = Skill(
        "mattpocock/skills/skills/engineering/tdd#main", Level.SHOWN, trial=True
    )
    with (
        patch("bakelib.space.PythonSpace._lint_fast"),
        patch.object(bakefile.MyBakebook, "_lint_shell"),
        patch.object(bakefile.MyBakebook, "_assert_global_fnox_empty"),
        patch.object(bakefile.MyBakebook, "_lint_brewfiles"),
        patch.object(bakefile.MyBakebook, "_lint_secret_writers"),
        patch.object(bakefile.MyBakebook, "_lint_global_skills"),
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={upstream}
        ),
        pytest.raises(SystemExit, match="trial is only for Own skills"),
    ):
        bakebook._lint_fast()


def test_after_dropping_the_flag_setup_installs_it_from_main(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    private_apm: Path,
    declared: None,
) -> None:
    bakebook._setup_dotfiles()
    promoted = Skill("owner/own/src/skills/drafting#main", Level.USER_ONLY)
    seen: list[bool] = []
    run = fake_ctx.run

    def record(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "install"]:
            # apm would otherwise deploy through the link into the checkout
            seen.append((home / ".agents/skills/drafting").is_symlink())
        return run(cmd, **kwargs)

    with (
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, promoted}
        ),
        patch.object(fake_ctx, "run", side_effect=record),
    ):
        bakebook._setup_dotfiles()
    assert seen == [False]
    assert _apm_runs(fake_ctx)[-1] == (
        ["apm", "install", "-g"],
        {"APM_HOME": str(private_apm)},
    )
    manifest = yaml.safe_load((private_apm / "apm.yml").read_text())
    assert "owner/own/src/skills/drafting#main" in manifest["dependencies"]["apm"]


def test_setup_leaves_a_link_bake_did_not_make(
    bakebook: bakefile.MyBakebook, home: Path, tmp_path: Path, declared: None
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = home / ".agents/skills/grilling"
    link.parent.mkdir(parents=True)
    link.symlink_to(elsewhere)
    bakebook._setup_dotfiles()
    assert link.readlink() == elsewhere


DRAFTING_LOCKED = {
    "repo_url": "owner/own",
    "host": "github.com",
    "resolved_ref": "main",
    "virtual_path": "src/skills/drafting",
}


def test_setup_replaces_an_installed_copy_with_the_trial_link_once_it_goes_on_trial(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path, on_trial: Path
) -> None:
    _commit(
        private_apm,
        CURRENT,
        [
            _deployed(GRILLING_LOCKED, "grilling"),
            _deployed(DRAFTING_LOCKED, "drafting"),
        ],
    )
    _install(home, "drafting")
    bakebook._setup_dotfiles()
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, DRAFTING}
    ):
        bakebook._setup_dotfiles()
    assert (home / ".agents/skills/drafting").readlink() == on_trial
    assert (home / ".claude/skills/drafting/SKILL.md").is_file()


def test_setup_does_not_remove_a_trial_link_as_a_dropped_skill(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    home: Path,
    on_trial: Path,
    declared: None,
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    # the last install deployed drafting; its copy has since gone and Apply linked the trial
    skills.write_deployed(skills.deployed_record(), {"grilling", "drafting"})
    bakebook._apply()
    with patch.object(global_skills, "console") as console:
        bakebook._setup_dotfiles()
    assert (home / ".agents/skills/drafting").readlink() == on_trial
    warned = " ".join(c.args[0] for c in console.warning.call_args_list)
    assert "Removed skill drafting" not in warned


def test_setup_never_removes_a_tool_skill_the_lock_once_deployed(
    bakebook: bakefile.MyBakebook, private_apm: Path, tool_skills: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _install(tool_skills, "orca-cli")
    # an earlier install deployed orca-cli; it is now declared as Orca's
    skills.write_deployed(skills.deployed_record(), {"grilling", "orca-cli"})
    bakebook._setup_dotfiles()
    assert (tool_skills / ".agents/skills/orca-cli/SKILL.md").is_file()
    assert (tool_skills / ".claude/skills/orca-cli").is_symlink()


def test_update_moves_every_pin_with_apm_home(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    bakebook._update_dotfiles()
    assert _apm_runs(fake_ctx) == [
        (["apm", "update", "-g", "--yes"], {"APM_HOME": str(_apm_home(home))})
    ]


def test_with_private_update_moves_the_committed_lock(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    bakebook._update_dotfiles()
    assert _apm_runs(fake_ctx) == [
        (["apm", "update", "-g", "--yes"], {"APM_HOME": str(private_apm)})
    ]


def test_update_prints_the_diff_of_the_lock_and_skill_files(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    private_apm: Path,
    home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    grilling = {**GRILLING_LOCKED, "deployed_files": [".agents/skills/grilling"]}
    _commit(private_apm, CURRENT, [grilling, TIDY_LOCKED])
    installed = home / ".agents" / "skills" / "grilling"
    installed.mkdir(parents=True)
    (installed / "SKILL.md").write_text("Ask one question at a time.\n")
    (installed / "notes.md").write_text("unchanged\n")
    run = fake_ctx.run

    def upstream_moved(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "update"]:
            moved = {**grilling, "resolved_ref": "v1.4.0"}
            _commit(private_apm, CURRENT, [moved, TIDY_LOCKED])
            (installed / "SKILL.md").write_text("Ask one question, then wait.\n")
            (installed / "examples.md").write_text("A new file.\n")
        return run(cmd, **kwargs)

    with patch.object(fake_ctx, "run", side_effect=upstream_moved):
        bakebook._update_dotfiles()
    out = capsys.readouterr().out
    assert "-  resolved_ref: v1.3.2\n+  resolved_ref: v1.4.0" in out
    assert "--- ~/.agents/skills/grilling/SKILL.md" in out
    assert "-Ask one question at a time.\n+Ask one question, then wait." in out
    assert "+++ ~/.agents/skills/grilling/examples.md" in out
    assert "notes.md" not in out


def test_update_says_so_when_no_skill_changed(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    bakebook._update_dotfiles()
    assert "Global skills unchanged" in capsys.readouterr().out


def test_setup_never_moves_a_pin(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    bakebook._setup_dotfiles()
    assert [c for c, _ in _apm_runs(fake_ctx) if "update" in c] == []


def test_update_after_dropping_the_flag_never_deploys_through_the_trial_link(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path, declared: None
) -> None:
    bakebook._apply()
    promoted = Skill("owner/own/src/skills/drafting#main", Level.USER_ONLY)
    seen: list[bool] = []
    run = fake_ctx.run

    def record(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "update"]:
            seen.append((home / ".agents/skills/drafting").is_symlink())
        return run(cmd, **kwargs)

    with (
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, promoted}
        ),
        patch.object(fake_ctx, "run", side_effect=record),
    ):
        bakebook._update_dotfiles()
    assert seen == [False]


def _update_writes_lock(
    fake_ctx: FakeCtx, apm_home: Path, deps: list
) -> AbstractContextManager[object]:
    run = fake_ctx.run

    def update(cmd: list[str], **kwargs: object) -> object:
        if cmd[:2] == ["apm", "update"]:
            (apm_home / "apm.lock.yaml").write_text(
                yaml.safe_dump({"dependencies": deps})
            )
        return run(cmd, **kwargs)

    return patch.object(fake_ctx, "run", side_effect=update)


def test_update_removes_a_skill_its_relock_no_longer_deploys(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    tdd = "mattpocock/skills/skills/engineering/tdd#main"
    deployed = [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TDD_LOCKED, "tdd")]
    _commit(private_apm, [*CURRENT, tdd], deployed)
    for name in ("grilling", "tdd"):
        _install(home, name)
    bakebook._setup_dotfiles()
    with _update_writes_lock(
        fake_ctx, private_apm, [_deployed(GRILLING_LOCKED, "grilling")]
    ):
        bakebook._update_dotfiles()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
    assert "tdd" not in _skill_entries(home, ".claude/skills")


def test_setup_after_update_removes_a_skill_update_deployed_and_the_lock_dropped(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _install(home, "grilling")
    bakebook._setup_dotfiles()
    (home / ".agents/skills/tidy").mkdir()
    with _update_writes_lock(
        fake_ctx,
        private_apm,
        [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TIDY_LOCKED, "tidy")],
    ):
        bakebook._update_dotfiles()
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    bakebook._setup_dotfiles()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
