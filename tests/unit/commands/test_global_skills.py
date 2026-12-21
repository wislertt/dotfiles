import json
import shutil
import tomllib
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
import yaml

from src.python import bakefile
from src.python.commands import global_skills, machine, private_skills
from src.python.commands.public_skills import PublicSkillsMixin
from src.python.core import repo, signing, skills
from src.python.core.skills import GitSkill, OwnSkill, Skill, ToolSkill
from tests.unit.conftest import FakeCtx, run_steps

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0")
ON_GITLAB = Skill(
    GitSkill(
        git="https://gitlab.example/team/skills.git", path="skills/tidy", ref="^2.0.0"
    ),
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
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv(machine.NAME_VAR, "test-mac")
    with (
        patch.object(bakefile.MyBakebook, "_assert_dotfiles_readiness"),
        patch.object(signing.SigningKey, "for_this_machine"),
        patch.object(
            bakefile.MyBakebook,
            "_get_global_skills",
            return_value={GRILLING, ON_GITLAB},
        ),
        patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value=set()),
        patch.object(bakefile.MyBakebook, "_get_own_skills", return_value=set()),
        patch.object(bakefile.MyBakebook, "_placement_manifest", return_value=None),
    ):
        yield home


def _setup(bakebook: bakefile.MyBakebook) -> None:
    run_steps(bakebook._get_setup_dev_steps(), "global-skills", "apply", "signing-key")


def _update(bakebook: bakefile.MyBakebook) -> None:
    run_steps(bakebook._get_update_steps(), "global-skills", "signing-key")


def _apm_home(home: Path) -> Path:
    return home / ".local" / "state" / "dotfiles" / "apm"


def _library(home: Path) -> Path:
    return home / ".local/share/dotfiles/skill-library/.agents/skills"


def _apm_args(cmd: list[str]) -> list[str] | None:
    """The apm part of a command bake runs through `mise exec apm -- env HOME=<library home>`."""
    if cmd[:3] != ["mise", "exec", "apm"] or "env" not in cmd:
        return None
    return cmd[cmd.index("apm", cmd.index("env")) :]


def _apm_runs(fake_ctx: FakeCtx) -> list[tuple[list[str], dict[str, str]]]:
    return [
        (args, env)
        for cmd, env in zip(fake_ctx.commands, fake_ctx.envs, strict=True)
        if (args := _apm_args(cmd))
    ]


def test_setup_installs_global_skills_with_apm_home_before_apply(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    _setup(bakebook)
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g"], {"APM_HOME": str(_apm_home(home))})
    ]
    runs = [" ".join(c) for c in fake_ctx.commands]
    install = next(i for i, c in enumerate(runs) if "apm install" in c)
    assert install < runs.index("mise dotfiles apply")


def test_apm_runs_with_home_at_the_library_so_it_installs_there(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    _setup(bakebook)
    _update(bakebook)
    runs = [c for c in fake_ctx.commands if _apm_args(c)]
    env = [
        "mise",
        "exec",
        "apm",
        "--",
        "env",
        f"HOME={_library(home).parent.parent}",
        f"XDG_CONFIG_HOME={home / '.config'}",
    ]
    assert runs == [
        [*env, "apm", "install", "-g"],
        [*env, "apm", "update", "-g", "--yes"],
    ]


def test_setup_writes_the_manifest_from_the_declarations(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    _setup(bakebook)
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
    agents = home / ".agents" / "skills"
    assert not claude.is_symlink()
    assert sorted(p.name for p in claude.iterdir()) == ["grilling", "tidy"]
    for name in ("grilling", "tidy"):
        assert (claude / name).readlink() == Path("../../.agents/skills") / name
        assert (agents / name).readlink() == Path(
            "../../.local/share/dotfiles/skill-library/.agents/skills", name
        )
    assert _apm_runs(fake_ctx) == []


def test_apply_resolves_a_link_once_the_skill_is_installed(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    installed = _library(home) / "grilling"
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
    _setup(bakebook)
    assert not [c for c, _ in _apm_runs(fake_ctx) if "runtime" in c]


def test_the_public_bakebook_declares_mattpococks_whole_package_at_its_newest_release(
    bakebook: bakefile.MyBakebook,
) -> None:
    assert Skill("mattpocock/skills#>=1.3.0") in bakebook._get_global_skills()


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
    _setup(bakebook)
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g", "--frozen"], {"APM_HOME": str(private_apm)})
    ]


def test_with_private_a_dropped_declaration_is_relocked_and_removed(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    tdd = "mattpocock/skills/skills/engineering/tdd#main"
    _commit(private_apm, [*CURRENT, tdd], [GRILLING_LOCKED, TIDY_LOCKED, TDD_LOCKED])
    _setup(bakebook)
    # --frozen keeps a package the lock still holds; only a plain install drops it from the lock
    assert _apm_runs(fake_ctx) == [
        (["apm", "install", "-g"], {"APM_HOME": str(private_apm)})
    ]
    manifest = yaml.safe_load((private_apm / "apm.yml").read_text())
    assert manifest["dependencies"]["apm"] == CURRENT


def test_with_private_and_no_lock_yet_setup_writes_the_manifest_there_and_locks(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    _setup(bakebook)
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
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    _commit(private_apm, CURRENT[1:], [GRILLING_LOCKED])
    with failed_with("apm.yml"):
        bakebook._lint_global_skills()


def test_with_private_lint_fails_when_the_lock_no_longer_matches_the_manifest(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED])
    with failed_with("apm.lock.yaml"):
        bakebook._lint_global_skills()


def test_with_private_lint_fails_when_there_is_no_lock(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    _commit(private_apm, CURRENT, [])
    (private_apm / "apm.lock.yaml").unlink()
    with failed_with("apm.lock.yaml"):
        bakebook._lint_global_skills()


def test_without_private_lint_checks_no_manifest(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    bakebook._lint_global_skills()


def test_lint_runs_the_global_skills_check(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    del private_apm
    with failed_with("apm.yml"):
        run_steps(bakebook._get_lint_steps(), "global-skills")


def test_the_private_mixin_adds_its_declarations_to_the_public_ones(
    fake_repo: Path,
) -> None:
    module = fake_repo / "private" / "src" / "python" / "global_skills.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        "from src.python.commands.public_skills import PublicSkillsMixin\n"
        "from src.python.core.skills import Skill\n\n\n"
        "class PrivateSkillsMixin(PublicSkillsMixin):\n"
        "    def _get_global_skills(self):\n"
        "        return super()._get_global_skills() | {\n"
        '            Skill("owner/own/src/skills/commit#main")\n'
        "        }\n"
    )
    mixin = private_skills.private_or_public_skills_mixin(fake_repo)
    declared = mixin._get_global_skills(object.__new__(mixin))
    assert {
        Skill("owner/own/src/skills/commit#main"),
        Skill("mattpocock/skills#>=1.3.0"),
    } <= declared


def test_without_private_the_public_declarations_stand_alone(fake_repo: Path) -> None:
    assert private_skills.private_or_public_skills_mixin(fake_repo) is PublicSkillsMixin


def test_apply_leaves_skill_visibility_to_each_skills_header(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    bakebook._apply()
    assert not (home / ".local/state/dotfiles/claude/settings.json").exists()


def test_no_merge_entry_sets_skill_visibility() -> None:
    entries = tomllib.loads((repo.ROOT / "mise.toml").read_text())["dotfiles"]
    assert "~/.claude/settings.json/skills" not in entries


def test_apply_leaves_every_skill_file_alone(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    installed = _library(home) / "grilling"
    installed.mkdir(parents=True)
    skill_md = "---\nname: grilling\ndescription: Grill the user\n---\n"
    (installed / "SKILL.md").write_text(skill_md)
    bakebook._apply()
    assert [p.name for p in installed.iterdir()] == ["SKILL.md"]
    assert (installed / "SKILL.md").read_text() == skill_md


def test_public_settings_turn_off_synced_and_bundled_skills() -> None:
    entries = tomllib.loads((repo.ROOT / "mise.toml").read_text())["dotfiles"]
    entry = entries["~/.claude/settings.json/public"]
    assert entry["merge"] is True
    settings = json.loads((repo.ROOT / entry["source"]).read_text())
    assert settings["syncClaudeAiSkills"] is False
    assert settings["disableBundledSkills"] is True


ORCA_CLI = ToolSkill("orca-cli", owner="Orca")
ORCHESTRATION = ToolSkill("orchestration", owner="Orca")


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
    _setup(bakebook)
    manifest = (_apm_home(tool_skills) / "apm.yml").read_text()
    assert "orca" not in manifest and "orchestration" not in manifest
    assert [c for c, _ in _apm_runs(fake_ctx)] == [["apm", "install", "-g"]]


def test_apply_does_not_link_tool_skills(
    bakebook: bakefile.MyBakebook, tool_skills: Path
) -> None:
    bakebook._apply()
    claude = tool_skills / ".claude" / "skills"
    assert sorted(p.name for p in claude.iterdir()) == ["grilling", "tidy"]
    assert not _library(tool_skills).exists()


def test_apply_links_a_tool_skill_into_the_library_from_where_its_tool_installs_it(
    bakebook: bakefile.MyBakebook, tool_skills: Path
) -> None:
    orca = tool_skills / ".agents/skills/orca-cli"
    orca.mkdir(parents=True)
    (orca / "SKILL.md").write_text("---\nname: orca-cli\n---\n")
    bakebook._apply()
    assert (_library(tool_skills) / "orca-cli/SKILL.md").is_file()
    assert orca.is_dir() and not orca.is_symlink()
    assert not (tool_skills / ".claude/skills/orca-cli").exists()
    shutil.rmtree(orca)
    bakebook._apply()
    assert not (_library(tool_skills) / "orca-cli").is_symlink()


def test_lint_fails_on_a_tool_skill_also_declared_with_a_source(
    bakebook: bakefile.MyBakebook,
    home: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    del home
    clash = ToolSkill("grilling", owner="Orca")
    with (
        patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={clash}),
        failed_with("grilling"),
    ):
        bakebook._lint_skills_declared_once()


def _deployed(locked: dict[str, str], name: str) -> dict[str, object]:
    return {
        **locked,
        "deployed_files": [f".agents/skills/{name}", f".agents/skills/{name}/SKILL.md"],
    }


def _install(home: Path, name: str) -> None:
    """A skill an install put in the library, linked as Apply links it."""
    folder = _library(home) / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    agent = home / ".agents" / "skills" / name
    agent.parent.mkdir(parents=True, exist_ok=True)
    agent.symlink_to(
        Path("../../.local/share/dotfiles/skill-library/.agents/skills", name),
        target_is_directory=True,
    )
    _link_for_claude(home, name)


def _install_before_the_library(home: Path, name: str) -> None:
    """A skill an install put straight into ~/.agents/skills, before the library."""
    folder = home / ".agents" / "skills" / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    _link_for_claude(home, name)


def _link_for_claude(home: Path, name: str) -> None:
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
    _setup(bakebook)
    # another machine dropped tdd and committed; this one pulls the new lock
    _commit(
        private_apm,
        CURRENT,
        [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TIDY_LOCKED, "tidy")],
    )
    _setup(bakebook)
    assert "tdd" not in _skill_entries(home, ".agents/skills")
    assert "tdd" not in _skill_entries(home, ".claude/skills")
    assert _skill_entries(home, str(_library(home))) == ["grilling"]
    assert (home / ".claude/skills/grilling/SKILL.md").is_file()


def test_setup_never_deletes_a_skill_folder_no_install_deployed(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _install(home, "draft")
    _setup(bakebook)
    _commit(private_apm, CURRENT, [_deployed(TIDY_LOCKED, "tidy")])
    _setup(bakebook)
    assert "draft" in _skill_entries(home, ".agents/skills")
    assert not (home / ".claude/skills/draft").is_symlink()


def test_apply_removes_the_links_of_undeclared_skills(
    bakebook: bakefile.MyBakebook, home: Path, tmp_path: Path
) -> None:
    _install(home, "dropped")
    gone = home / ".agents/skills/gone"
    gone.symlink_to(tmp_path / "missing")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (_library(home) / "stale").symlink_to(elsewhere)
    bakebook._apply()
    assert _skill_entries(home, ".claude/skills") == ["grilling", "tidy"]
    assert _skill_entries(home, ".agents/skills") == ["dropped", "grilling", "tidy"]
    # a folder may be the only copy, so it stays for Tidy to name
    assert _skill_entries(home, str(_library(home))) == ["dropped"]


def test_apply_keeps_a_declared_skills_link_before_it_is_installed(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    bakebook._apply()
    assert (home / ".claude/skills/grilling").is_symlink()


def test_apply_keeps_a_skill_link_on_the_keep_list(
    bakebook: bakefile.MyBakebook, home: Path, fake_repo: Path
) -> None:
    _install(home, "draft")
    _install(home, "scratch")
    (fake_repo / "src/lib/keep.toml").write_text(
        '"skill:draft" = "a draft in progress"\n'
        '"skill-link:scratch" = "linked by hand"\n'
    )
    bakebook._apply()
    assert {"draft", "scratch"} <= set(_skill_entries(home, ".claude/skills"))


def test_apply_never_removes_a_tool_skills_link(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    link = home / ".claude/skills/orca-cli"
    link.parent.mkdir(parents=True)
    link.symlink_to(home / "missing")
    with patch.object(
        bakefile.MyBakebook,
        "_get_tool_skills",
        return_value={ToolSkill("orca-cli", "orca")},
    ):
        bakebook._apply()
    assert link.is_symlink()


def test_without_private_setup_removes_a_skill_the_install_no_longer_deploys(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    lock = _apm_home(home) / "apm.lock.yaml"
    deployed = [[_deployed(GRILLING_LOCKED, "grilling"), _deployed(TDD_LOCKED, "tdd")]]
    run = fake_ctx.run

    def install(cmd: list[str], **kwargs: object) -> object:
        if (_apm_args(cmd) or [])[:2] == ["apm", "install"]:
            lock.write_text(yaml.safe_dump({"dependencies": deployed[0]}))
        return run(cmd, **kwargs)

    for name in ("grilling", "tdd"):
        _install(home, name)
    with patch.object(fake_ctx, "run", side_effect=install):
        _setup(bakebook)
        deployed[0] = [_deployed(GRILLING_LOCKED, "grilling")]
        _setup(bakebook)
    assert _skill_entries(home, str(_library(home))) == ["grilling"]
    assert "tdd" not in _skill_entries(home, ".agents/skills")
    assert "tdd" not in _skill_entries(home, ".claude/skills")


def test_setup_leaves_a_dropped_skill_name_that_claude_holds_as_something_else(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(TDD_LOCKED, "tdd")])
    _setup(bakebook)
    (home / ".claude/skills/tdd").unlink()
    (home / ".claude/skills/tdd").mkdir()
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _setup(bakebook)
    assert (home / ".claude/skills/tdd").is_dir()


def test_apply_never_removes_a_skill_the_lock_dropped(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(TDD_LOCKED, "tdd")])
    _install(home, "tdd")
    _setup(bakebook)
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    bakebook._apply()
    assert _skill_entries(home, str(_library(home))) == ["tdd"]


DRAFTING = OwnSkill("drafting")


@pytest.fixture
def own_folder(private_apm: Path, fake_repo: Path) -> Path:
    """An Own skill's folder in the private checkout."""
    del private_apm
    folder = fake_repo / "private" / "src" / "skills" / "drafting"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: drafting\n---\n")
    return folder


@pytest.fixture
def declared(own_folder: Path) -> Iterator[None]:
    del own_folder
    with patch.object(bakefile.MyBakebook, "_get_own_skills", return_value={DRAFTING}):
        yield


def test_an_own_skill_is_never_in_the_manifest(
    bakebook: bakefile.MyBakebook, private_apm: Path, declared: None
) -> None:
    _setup(bakebook)
    manifest = yaml.safe_load((private_apm / "apm.yml").read_text())
    assert "drafting" not in json.dumps(manifest)


def test_apply_links_an_own_skill_to_the_private_checkout_so_an_edit_is_live(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    own_folder: Path,
    declared: None,
) -> None:
    bakebook._apply()
    assert (_library(home) / "drafting").readlink() == own_folder
    assert (home / ".agents/skills/drafting").resolve() == own_folder.resolve()
    (own_folder / "SKILL.md").write_text(
        "---\nname: drafting\ndescription: edited\n---\n"
    )
    assert "edited" in (home / ".claude/skills/drafting/SKILL.md").read_text()
    assert _apm_runs(fake_ctx) == []


def test_apply_moves_an_own_skills_link_from_its_checkout_to_the_library(
    bakebook: bakefile.MyBakebook, home: Path, own_folder: Path, declared: None
) -> None:
    before = home / ".agents/skills/drafting"
    before.parent.mkdir(parents=True)
    before.symlink_to(own_folder, target_is_directory=True)
    bakebook._apply()
    assert before.readlink() == Path(
        "../../.local/share/dotfiles/skill-library/.agents/skills/drafting"
    )
    assert (_library(home) / "drafting").readlink() == own_folder


def test_apply_leaves_something_else_in_place_of_an_own_link(
    bakebook: bakefile.MyBakebook, home: Path, declared: None
) -> None:
    installed = _library(home) / "drafting"
    installed.mkdir(parents=True)
    with patch.object(global_skills, "console") as console:
        bakebook._apply()
    assert installed.is_dir() and not installed.is_symlink()
    warned = " ".join(c.args[0] for c in console.warning.call_args_list)
    assert "Not linking Own skill drafting" in warned


def test_lint_fails_for_an_own_skill_with_no_folder_in_the_checkout(
    bakebook: bakefile.MyBakebook,
    home: Path,
    private_apm: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    del home, private_apm
    with (
        patch.object(bakefile.MyBakebook, "_get_own_skills", return_value={DRAFTING}),
        failed_with("Own skill with no .*: drafting"),
    ):
        bakebook._lint_own_skills()


def test_lint_fails_on_an_own_skill_also_declared_with_a_source(
    bakebook: bakefile.MyBakebook,
    home: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    del home
    clash = OwnSkill("grilling")
    with (
        patch.object(bakefile.MyBakebook, "_get_own_skills", return_value={clash}),
        failed_with("more than once.*grilling"),
    ):
        bakebook._lint_skills_declared_once()


def test_setup_leaves_a_link_bake_did_not_make(
    bakebook: bakefile.MyBakebook, home: Path, tmp_path: Path, declared: None
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = home / ".agents/skills/grilling"
    link.parent.mkdir(parents=True)
    link.symlink_to(elsewhere)
    _setup(bakebook)
    assert link.readlink() == elsewhere


DRAFTING_LOCKED = {
    "repo_url": "owner/own",
    "host": "github.com",
    "resolved_ref": "main",
    "virtual_path": "src/skills/drafting",
}


def test_setup_replaces_a_copy_apm_installed_with_the_own_link(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path, own_folder: Path
) -> None:
    _commit(
        private_apm,
        CURRENT,
        [
            _deployed(GRILLING_LOCKED, "grilling"),
            _deployed(DRAFTING_LOCKED, "drafting"),
        ],
    )
    _install_before_the_library(home, "drafting")
    skills.write_deployed(skills.deployed_record(), {"grilling", "drafting"})
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    with patch.object(bakefile.MyBakebook, "_get_own_skills", return_value={DRAFTING}):
        _setup(bakebook)
    assert (_library(home) / "drafting").readlink() == own_folder
    assert (home / ".claude/skills/drafting/SKILL.md").is_file()


def test_setup_does_not_remove_an_own_link_as_a_dropped_skill(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    home: Path,
    own_folder: Path,
    declared: None,
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    # an earlier install deployed drafting; Apply has since linked it from the checkout
    skills.write_deployed(skills.deployed_record(), {"grilling", "drafting"})
    bakebook._apply()
    with patch.object(global_skills, "console") as console:
        _setup(bakebook)
    assert (_library(home) / "drafting").readlink() == own_folder
    warned = " ".join(c.args[0] for c in console.warning.call_args_list)
    assert "Removed skill drafting" not in warned


def test_setup_keeps_a_real_folder_under_an_own_skills_name_and_warns(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path, declared: None
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    # possibly the only copy of the Own skill, made by hand
    _install_before_the_library(home, "drafting")
    skills.write_deployed(skills.deployed_record(), {"grilling", "drafting"})
    with patch.object(global_skills, "console") as console:
        _setup(bakebook)
    assert (home / ".agents/skills/drafting/SKILL.md").is_file()
    warned = " ".join(c.args[0] for c in console.warning.call_args_list)
    assert "Kept ~/.agents/skills/drafting" in warned
    assert "Removed skill drafting" not in warned


def test_setup_never_removes_a_tool_skill_the_lock_once_deployed(
    bakebook: bakefile.MyBakebook, private_apm: Path, tool_skills: Path
) -> None:
    _commit(private_apm, CURRENT, [_deployed(GRILLING_LOCKED, "grilling")])
    _install(tool_skills, "orca-cli")
    # an earlier install deployed orca-cli; it is now declared as Orca's
    skills.write_deployed(skills.deployed_record(), {"grilling", "orca-cli"})
    _setup(bakebook)
    assert (tool_skills / ".agents/skills/orca-cli/SKILL.md").is_file()
    assert (tool_skills / ".claude/skills/orca-cli").is_symlink()


def test_update_moves_every_pin_with_apm_home(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    _update(bakebook)
    assert _apm_runs(fake_ctx) == [
        (["apm", "update", "-g", "--yes"], {"APM_HOME": str(_apm_home(home))})
    ]


def test_with_private_update_moves_the_committed_lock(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    _update(bakebook)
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
    installed = _library(home) / "grilling"
    installed.mkdir(parents=True)
    (installed / "SKILL.md").write_text("Ask one question at a time.\n")
    (installed / "notes.md").write_text("unchanged\n")
    run = fake_ctx.run

    def upstream_moved(cmd: list[str], **kwargs: object) -> object:
        if (_apm_args(cmd) or [])[:2] == ["apm", "update"]:
            moved = {**grilling, "resolved_ref": "v1.4.0"}
            _commit(private_apm, CURRENT, [moved, TIDY_LOCKED])
            (installed / "SKILL.md").write_text("Ask one question, then wait.\n")
            (installed / "examples.md").write_text("A new file.\n")
        return run(cmd, **kwargs)

    with patch.object(fake_ctx, "run", side_effect=upstream_moved):
        _update(bakebook)
    out = capsys.readouterr().out
    assert "-  resolved_ref: v1.3.2\n+  resolved_ref: v1.4.0" in out
    library = "~/.local/share/dotfiles/skill-library/.agents/skills"
    assert f"--- {library}/grilling/SKILL.md" in out
    assert "-Ask one question at a time.\n+Ask one question, then wait." in out
    assert f"+++ {library}/grilling/examples.md" in out
    assert "notes.md" not in out


def test_update_says_so_when_no_skill_changed(
    bakebook: bakefile.MyBakebook,
    private_apm: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    _update(bakebook)
    assert "Global skills unchanged" in capsys.readouterr().out


def test_setup_never_moves_a_pin(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path
) -> None:
    _commit(private_apm, CURRENT, [GRILLING_LOCKED, TIDY_LOCKED])
    _setup(bakebook)
    assert [c for c, _ in _apm_runs(fake_ctx) if "update" in c] == []


PACKAGE = Skill("mattpocock/skills#^1.3.0")
PACKAGE_LOCKED = {
    "repo_url": "mattpocock/skills",
    "host": "github.com",
    "resolved_ref": "v1.3.2",
    "constraint": "^1.3.0",
    "deployed_files": [
        ".agents/skills/grilling",
        ".agents/skills/grilling/SKILL.md",
        ".agents/skills/tdd",
        ".agents/skills/tdd/SKILL.md",
    ],
}


def test_apply_links_each_skill_a_package_deploys_by_its_lock_name(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, ["mattpocock/skills#^1.3.0"], [PACKAGE_LOCKED])
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={PACKAGE}
    ):
        bakebook._apply()
    assert _skill_entries(home, ".claude/skills") == ["grilling", "tdd"]


def test_two_packages_from_repos_with_the_same_name_are_not_declared_twice(
    bakebook: bakefile.MyBakebook,
) -> None:
    other = Skill("someone/skills#^1.0.0")
    with patch.object(
        bakefile.MyBakebook, "_get_global_skills", return_value={PACKAGE, other}
    ):
        bakebook._lint_skills_declared_once()


def _apm_deploying(
    fake_ctx: FakeCtx, apm_home: Path, deps: list[dict[str, object]]
) -> Callable[..., object]:
    """Stands in for apm install: writes the lock and each skill under the HOME bake gives it."""
    run = fake_ctx.run

    def install(cmd: list[str], **kwargs: object) -> object:
        if (_apm_args(cmd) or [])[:2] == ["apm", "install"]:
            lib_home = Path(next(a for a in cmd if a.startswith("HOME="))[5:])
            apm_home.mkdir(parents=True, exist_ok=True)
            (apm_home / "apm.lock.yaml").write_text(
                yaml.safe_dump({"dependencies": deps})
            )
            for dep in deps:
                for f in cast("list[str]", dep["deployed_files"]):
                    if f.endswith("SKILL.md"):
                        (lib_home / f).parent.mkdir(parents=True, exist_ok=True)
                        (lib_home / f).write_text("---\nname: x\n---\n")
        return run(cmd, **kwargs)

    return install


def test_setup_installs_into_the_library_and_links_each_skill_to_every_agent(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    _commit(private_apm, CURRENT, [])
    deps = [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TIDY_LOCKED, "tidy")]
    with patch.object(
        fake_ctx, "run", side_effect=_apm_deploying(fake_ctx, private_apm, deps)
    ):
        _setup(bakebook)
    assert _skill_entries(home, str(_library(home))) == ["grilling", "tidy"]
    for name in ("grilling", "tidy"):
        agent = home / ".agents/skills" / name
        assert agent.is_symlink()
        assert agent.resolve() == (_library(home) / name).resolve()
        assert (home / ".claude/skills" / name / "SKILL.md").is_file()


def test_setup_moves_a_skill_an_earlier_install_put_in_agent_skills_into_the_library(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, private_apm: Path, home: Path
) -> None:
    deps = [_deployed(GRILLING_LOCKED, "grilling")]
    _commit(private_apm, CURRENT, deps)
    _install_before_the_library(home, "grilling")
    _install_before_the_library(home, "draft")
    skills.write_deployed(skills.deployed_record(), {"grilling"})
    with patch.object(
        fake_ctx, "run", side_effect=_apm_deploying(fake_ctx, private_apm, deps)
    ):
        _setup(bakebook)
    assert (home / ".agents/skills/grilling").is_symlink()
    assert (home / ".claude/skills/grilling/SKILL.md").is_file()
    # no install deployed it, so it may be the only copy
    assert not (home / ".agents/skills/draft").is_symlink()


def test_apply_before_setup_leaves_an_earlier_installs_copies_and_says_to_run_setup(
    bakebook: bakefile.MyBakebook, private_apm: Path, home: Path
) -> None:
    _commit(
        private_apm,
        CURRENT,
        [_deployed(GRILLING_LOCKED, "grilling"), _deployed(TIDY_LOCKED, "tidy")],
    )
    for name in ("grilling", "tidy"):
        _install_before_the_library(home, name)
    skills.write_deployed(skills.deployed_record(), {"grilling", "tidy"})
    with patch.object(global_skills, "console") as console:
        bakebook._apply()
    assert (home / ".claude/skills/grilling/SKILL.md").is_file()
    assert not (home / ".agents/skills/grilling").is_symlink()
    warned = [c.args[0] for c in console.warning.call_args_list]
    assert warned == [
        (
            "2 skills still sit in ~/.agents/skills from an install before the skill "
            "library; run `bake setup-dev` to move them"
        )
    ]


def _place(home: Path, text: str) -> Path:
    """agent-home's placement manifest, in the form it is written there."""
    manifest = home / "agent-home" / "placement-manifest"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(text)
    return manifest


GRILLING_FOR_THE_USER = """# where each library skill lives
library ~/.local/share/dotfiles/skill-library/.agents/skills

[skills]
grilling user
tidy coo-main worker:implementer
# unused

[mcp]
user worker:general -- /bin/server
"""


@pytest.fixture
def placed(home: Path) -> Iterator[Path]:
    manifest = _place(home, GRILLING_FOR_THE_USER)
    with patch.object(
        bakefile.MyBakebook, "_placement_manifest", return_value=manifest
    ):
        yield manifest


def test_apply_links_only_the_user_group_at_user_level(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    del placed
    _install(home, "tidy")
    bakebook._apply()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
    assert _skill_entries(home, ".claude/skills") == ["grilling"]
    assert (home / ".agents/skills/grilling").readlink() == Path(
        "../../.local/share/dotfiles/skill-library/.agents/skills/grilling"
    )
    assert (_library(home) / "tidy/SKILL.md").is_file()


def test_a_skill_leaving_the_user_group_loses_its_links_but_keeps_its_library_entry(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    placed.write_text(GRILLING_FOR_THE_USER.replace("tidy coo-main", "tidy user"))
    _install(home, "tidy")
    bakebook._apply()
    assert _skill_entries(home, ".claude/skills") == ["grilling", "tidy"]
    placed.write_text(GRILLING_FOR_THE_USER)
    bakebook._apply()
    assert _skill_entries(home, ".agents/skills") == ["grilling"]
    assert _skill_entries(home, ".claude/skills") == ["grilling"]
    assert (_library(home) / "tidy/SKILL.md").is_file()


def test_apply_never_removes_a_real_folder_under_a_skill_outside_the_user_group(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    del placed
    drafted = home / ".claude/skills/tidy"
    drafted.mkdir(parents=True)
    bakebook._apply()
    assert drafted.is_dir() and not drafted.is_symlink()


def test_with_the_placement_manifest_missing_apply_links_no_skill_and_warns_once(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    (_library(home) / "grilling").mkdir(parents=True)
    placed.unlink()
    with patch.object(global_skills, "console") as console:
        bakebook._apply()
    assert not (home / ".agents/skills/grilling").is_symlink()
    assert not (home / ".claude/skills/grilling").is_symlink()
    warned = [c.args[0] for c in console.warning.call_args_list]
    assert warned == [
        (
            "Linking no skill at user level and removing none: the placement manifest "
            "~/agent-home/placement-manifest is missing"
        )
    ]


@pytest.mark.parametrize("text", ["", "[mcp]\nplaywright user -- npx x\n"])
def test_with_a_placement_manifest_lacking_a_skills_section_apply_removes_no_link_and_warns_once(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path, text: str
) -> None:
    for name in ("grilling", "tidy"):
        _install(home, name)
    placed.write_text(text)
    with patch.object(global_skills, "console") as console:
        bakebook._apply()
    assert _skill_entries(home, ".agents/skills") == ["grilling", "tidy"]
    assert _skill_entries(home, ".claude/skills") == ["grilling", "tidy"]
    warned = [c.args[0] for c in console.warning.call_args_list]
    assert warned == [
        (
            "Linking no skill at user level and removing none: the placement manifest "
            "~/agent-home/placement-manifest is unreadable or has no [skills] section"
        )
    ]
    assert bakebook._skill_strays(set()) == []


def test_apply_warns_about_a_user_group_skill_no_one_declares_but_not_a_tool_skill(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    placed.write_text(GRILLING_FOR_THE_USER + "\n[skills]\nghost user\norca-cli user\n")
    with (
        patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={ORCA_CLI}),
        patch.object(global_skills, "console") as console,
    ):
        bakebook._apply()
    warned = [c.args[0] for c in console.warning.call_args_list]
    assert warned == [
        (
            "Not linking ghost at user level: the placement manifest's user group "
            "names them, but no Global skill is declared by that name"
        )
    ]
    assert _skill_entries(home, ".claude/skills") == ["grilling"]


def test_tidy_names_a_user_level_link_outside_the_user_group(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    del placed
    _install(home, "tidy")
    strays = bakebook._skill_strays(set())
    assert sorted((s.kind, s.name) for s in strays) == [
        ("skill-link", "tidy"),
        ("skill-link", "tidy"),
    ]


def test_a_tool_skill_declared_by_name_keeps_its_user_level_link(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    del placed
    _install(home, "orca-cli")
    with patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={ORCA_CLI}):
        assert bakebook._unplaced_links({"grilling", "orca-cli"}) == []


def test_apply_leaves_a_hand_made_link_to_a_library_skill_outside_the_user_group(
    bakebook: bakefile.MyBakebook, home: Path, placed: Path
) -> None:
    del placed
    (_library(home) / "tidy").mkdir(parents=True)
    hand_made = home / ".agents/skills/tidy"
    hand_made.parent.mkdir(parents=True)
    hand_made.symlink_to(_library(home) / "tidy", target_is_directory=True)
    bakebook._apply()
    assert hand_made.is_symlink()
